"""Synthetic unit tests for omp-skill-governor (zero personal data)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from omp_skill_governor.cli import main
from omp_skill_governor.health import check_health
from omp_skill_governor.scanner import scan_skills
from omp_skill_governor.scoring import score_skills
from omp_skill_governor.telemetry import collect_telemetry


def _write_skill(root: Path, folder: str, name: str, desc: str, body: str = "", scripts: dict[str, str] | None = None) -> Path:
    sdir = root / folder
    sdir.mkdir(parents=True, exist_ok=True)
    content = f'---\nname: {name}\ndescription: "{desc}"\n---\n\n# {name}\n\n{body}\n'
    (sdir / "SKILL.md").write_text(content, encoding="utf-8")
    if scripts:
        sc_dir = sdir / "scripts"
        sc_dir.mkdir(exist_ok=True)
        for fname, code in scripts.items():
            (sc_dir / fname).write_text(code, encoding="utf-8")
    return sdir


class GovernorTests(unittest.TestCase):
    def test_scoring_tiers_rare_high_risk_and_oss_gate(self) -> None:
        rubric = {
            "skills": {
                "meta-validator": {
                    "mech": 5, "risk": 4, "waste": 4, "vol": 1,
                    "freq": 4, "build": 2, "impl_mode": "custom-stdlib",
                    "leverage": 5, "d0_level": "L3", "depends_on": [],
                },
                "meta-auditor": {
                    "mech": 4, "risk": 4, "waste": 5, "vol": 1,
                    "freq": 4, "build": 3, "impl_mode": "custom-stdlib",
                    "leverage": 5, "d0_level": "L1", "depends_on": ["meta-validator"],
                },
                "rare-pii-sanitizer": {
                    "mech": 5, "risk": 5, "waste": 2, "vol": 1,
                    "freq": 1, "build": 2, "impl_mode": "custom-stdlib",
                    "leverage": 2, "d0_level": "L1", "depends_on": [],
                },
                "volatile-scraper": {
                    "mech": 4, "risk": 1, "waste": 3, "vol": 5,
                    "freq": 2, "build": 4, "impl_mode": "custom-heavy",
                    "leverage": 1, "d0_level": "L1", "depends_on": [],
                },
                "pure-reasoning": {
                    "mech": 1, "risk": 2, "waste": 1, "vol": 1,
                    "freq": 5, "build": 3, "impl_mode": "custom-stdlib",
                    "leverage": 3, "d0_level": "L0", "depends_on": [],
                },
            }
        }
        scored = score_skills(rubric)
        by_name = {s.name: s for s in scored}

        # Wave 0 topological order: meta-validator before meta-auditor
        wave0 = [s.name for s in scored if s.wave == 0]
        self.assertEqual(wave0, ["meta-validator", "meta-auditor"])

        # Rare-but-high-risk still gets SCRIPT-GO because of max(Freq, 0.9*Risk, 0.8*Waste)
        self.assertEqual(by_name["rare-pii-sanitizer"].verdict, "SCRIPT-GO")
        self.assertFalse(by_name["rare-pii-sanitizer"].oss_gate_required)

        # Build >= 3 on SCRIPT-GO triggers OSS-First Gate
        self.assertTrue(by_name["meta-auditor"].oss_gate_required)

        # High volatility + high build cost suppresses scripting -> TEXT-ONLY
        self.assertEqual(by_name["volatile-scraper"].verdict, "TEXT-ONLY")

        # Pure reasoning (mech <= 1) stays TEXT-ONLY even with risk=2 and freq=5
        self.assertEqual(by_name["pure-reasoning"].verdict, "TEXT-ONLY")

    def test_cyclic_depends_on_rejected(self) -> None:
        rubric = {
            "skills": {
                "a": {"mech": 4, "risk": 4, "waste": 4, "vol": 1, "freq": 3, "build": 2, "leverage": 5, "d0_level": "L1", "depends_on": ["b"]},
                "b": {"mech": 4, "risk": 4, "waste": 4, "vol": 1, "freq": 3, "build": 2, "leverage": 5, "d0_level": "L1", "depends_on": ["a"]},
            }
        }
        with self.assertRaises(ValueError):
            score_skills(rubric)

    def test_invalid_nan_rejected(self) -> None:
        rubric = {
            "skills": {
                "bad": {"mech": float("nan"), "risk": 1, "waste": 1, "vol": 1, "freq": 1, "build": 1}
            }
        }
        with self.assertRaises(ValueError):
            score_skills(rubric)

    def test_telemetry_handles_malformed_jsonl_and_windows(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            now = datetime(2026, 12, 26, 12, 0, 0, tzinfo=UTC).timestamp()
            recent_iso = datetime.fromtimestamp(now - 5 * 86400, tz=UTC).isoformat()
            old_iso = datetime.fromtimestamp(now - 120 * 86400, tz=UTC).isoformat()

            session_file = Path(td) / "sess.jsonl"
            lines = [
                "{not valid json skill://broken",
                json.dumps({
                    "timestamp": recent_iso,
                    "message": {"content": [{"type": "toolCall", "name": "read", "arguments": {"path": "skill://hot-skill"}}]},
                }),
                json.dumps({
                    "timestamp": recent_iso,
                    "message": {"content": [{"type": "toolCall", "name": "read", "arguments": {"path": "skill://hot-skill/sub.md:1-10"}}]},
                }),
                json.dumps({
                    "timestamp": old_iso,
                    "message": {"content": [{"type": "toolCall", "name": "read", "arguments": {"path": "skill://old-skill"}}]},
                }),
            ]
            session_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

            rep = collect_telemetry(
                td,
                now_ts=now,
                known_skills=["hot-skill", "old-skill", "never-used"],
                unscripted_skills=["hot-skill"],
                promotion_reads_30d=2,
            )
            self.assertEqual(rep.files_scanned, 1)
            self.assertEqual(rep.malformed_lines, 1)
            self.assertEqual(rep.skills["hot-skill"].reads_30d, 2)
            self.assertEqual(rep.skills["old-skill"].reads_90d, 0)
            self.assertEqual(rep.skills["old-skill"].reads_total, 1)
            self.assertEqual(rep.promotion_candidates, ["hot-skill"])
            self.assertEqual(rep.dead_weight_candidates, ["never-used", "old-skill"])

    def test_scanner_and_health_checks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            r1 = Path(td) / "root1"
            r2 = Path(td) / "root2"
            _write_skill(
                r1, "alpha", "alpha",
                "Use when auditing local skill packages and checking drift. Not for creating new skills.",
                body="Legacy ref ~/.pi/agent/skills and jMunch.",
                scripts={"check.py": "print('ok')\n"},
            )
            _write_skill(
                r2, "alpha", "alpha",
                "Use when auditing local skill packages and checking drift <bad>.",
            )
            os.symlink(str(Path(td) / "nonexistent"), str(r1 / "broken-link"))

            scan = scan_skills([r1, r2])
            self.assertEqual(len(scan.skills), 2)
            self.assertIn("alpha", scan.duplicates)
            self.assertEqual(len(scan.broken_symlinks), 1)
            self.assertEqual(scan.skills[0].script_files, 1)
            self.assertGreater(scan.skills[0].drift_total, 0)

            rep = check_health(scan)
            codes = {i.code for i in rep.errors + rep.warnings}
            self.assertIn("DUPLICATE_SKILL", codes)
            self.assertIn("BROKEN_SYMLINK", codes)
            self.assertIn("ANGLE_BRACKETS", codes)
            self.assertIn("CLASSIC_PI_DRIFT", codes)

    def test_cli_score_invalid_rubric_exits_2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad_rubric = Path(td) / "bad.json"
            bad_rubric.write_text('{"skills": {}}', encoding="utf-8")
            rc = main(["score", "--skills-dir", td, "--rubric", str(bad_rubric), "--no-telemetry"])
            self.assertEqual(rc, 0)

            bad_rubric.write_text("{invalid", encoding="utf-8")
            rc = main(["score", "--skills-dir", td, "--rubric", str(bad_rubric), "--no-telemetry"])
            self.assertEqual(rc, 2)


if __name__ == "__main__":
    unittest.main()
