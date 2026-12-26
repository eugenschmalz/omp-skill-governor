"""Command-line interface for omp-skill-governor."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from pathlib import Path
from collections.abc import Sequence

from omp_skill_governor.health import check_health
from omp_skill_governor.scanner import scan_skills
from omp_skill_governor.scoring import score_skills
from omp_skill_governor.telemetry import collect_telemetry

DEFAULT_SKILL_DIRS = ["~/.omp/agent/skills", "~/.agents/skills"]
DEFAULT_SESSIONS_DIR = "~/.omp/agent/sessions"


def _atomic_write_json(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _load_json(path: str | Path) -> dict:
    with Path(path).expanduser().open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def _add_skills_dir_arg(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--skills-dir",
        action="append",
        dest="skills_dirs",
        help="Skill root directory (repeatable; defaults to ~/.omp/agent/skills and ~/.agents/skills)",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="omp-skill-governor",
        description="Zero-dependency 80/20 determinism scoring, telemetry, and health checks for OMP skills.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Scan skill directories for disk metrics and SHA-256 fingerprints")
    _add_skills_dir_arg(p_scan)
    p_scan.add_argument("--write-baseline", help="Atomically write skill SHA-256 baseline JSON to path")

    p_tel = sub.add_parser("telemetry", help="Read-only 30d/90d skill:// read counts from OMP session logs")
    _add_skills_dir_arg(p_tel)
    p_tel.add_argument("--sessions-dir", default=DEFAULT_SESSIONS_DIR, help="OMP sessions directory")
    p_tel.add_argument("--promotion-reads", type=int, default=5, help="30d read threshold for Promotion Signal")

    p_score = sub.add_parser("score", help="Score skills with 3-step 80/20 + Eng_ROI + Flywheel model")
    _add_skills_dir_arg(p_score)
    p_score.add_argument("--rubric", required=True, help="Path to rubric JSON file")
    p_score.add_argument("--sessions-dir", default=DEFAULT_SESSIONS_DIR, help="OMP sessions directory (optional)")
    p_score.add_argument("--no-telemetry", action="store_true", help="Ignore session telemetry and use rubric Freq")

    p_health = sub.add_parser("health", help="Run 'single organism' ecosystem health checks")
    _add_skills_dir_arg(p_health)
    p_health.add_argument("--baseline", help="Optional SHA-256 baseline JSON path for drift comparison")
    p_health.add_argument("--strict", action="store_true", help="Exit 1 if any health error is found")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    skills_dirs = args.skills_dirs or DEFAULT_SKILL_DIRS

    try:
        if args.command == "scan":
            res = scan_skills(skills_dirs)
            if args.write_baseline:
                baseline = {s.name: s.fingerprint for s in res.skills}
                _atomic_write_json(Path(args.write_baseline).expanduser(), baseline)
            if args.as_json:
                print(json.dumps(res.to_dict(), indent=2, ensure_ascii=False))
            else:
                print(f"Scanned {len(res.skills)} skills | total descriptionChars={res.total_description_chars} | duplicates={len(res.duplicates)} | broken_symlinks={len(res.broken_symlinks)}")
                for s in res.skills:
                    print(f"  {s.name:32s} lines={s.skill_md_lines:4d} scripts={s.script_files:2d}({s.script_lines:4d}L) desc={s.description_chars:3d}c drift={s.drift_total}")
            return 0

        if args.command == "telemetry":
            scan = scan_skills(skills_dirs)
            known = [s.name for s in scan.skills]
            unscripted = [s.name for s in scan.skills if s.script_files == 0]
            rep = collect_telemetry(
                args.sessions_dir,
                known_skills=known,
                unscripted_skills=unscripted,
                promotion_reads_30d=args.promotion_reads,
            )
            if args.as_json:
                print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
            else:
                print(f"Telemetry: files={rep.files_scanned} malformed={rep.malformed_lines} tracked_skills={len(rep.skills)}")
                active = sorted((s for s in rep.skills.values() if s.reads_90d > 0), key=lambda x: (-x.reads_30d, -x.reads_90d, x.name))
                for s in active[:20]:
                    print(f"  {s.name:32s} 30d={s.reads_30d:3d}  90d={s.reads_90d:3d}  suggested_freq={s.suggested_freq}")
                print(f"Promotion candidates (unscripted, >= {args.promotion_reads} reads/30d): {', '.join(rep.promotion_candidates) or 'none'}")
                print(f"Dead-weight candidates (0 reads/90d): {len(rep.dead_weight_candidates)} skills")
            return 0

        if args.command == "score":
            rubric = _load_json(args.rubric)
            scan = scan_skills(skills_dirs)
            scanned_map = {s.name: s for s in scan.skills}
            tel_map = None
            if not args.no_telemetry:
                tel_rep = collect_telemetry(args.sessions_dir, known_skills=scanned_map.keys())
                tel_map = tel_rep.skills
            scored = score_skills(rubric, scanned=scanned_map, telemetry=tel_map)
            if args.as_json:
                print(json.dumps([s.to_dict() for s in scored], indent=2, ensure_ascii=False))
            else:
                print(f"{'Wave':<24} {'Skill':<28} {'D*/L*':<7} {'D0':<4} {'dD':<4} {'Freq':<15} {'ROI':<6} {'Verdict':<13} {'OSS':<4} {'OMP-Ref'}")
                print("-" * 116)
                for s in scored:
                    oss = "YES" if s.oss_gate_required else "-"
                    ref = f"YES({s.drift_total})" if s.omp_refresh else "-"
                    print(
                        f"{s.wave_label:<24} {s.name:<28} {s.d_star:2d}/{s.l_star:2d}  "
                        f"{s.d0_level:<4} +{s.delta_d:<3d} {s.freq}({s.freq_source:<12}) "
                        f"{s.eng_roi:<6.3f} {s.verdict:<13} {oss:<4} {ref}"
                    )
            return 0

        if args.command == "health":
            scan = scan_skills(skills_dirs)
            baseline = _load_json(args.baseline) if args.baseline else None
            rep = check_health(scan, baseline=baseline)
            if args.as_json:
                print(json.dumps(rep.to_dict(), indent=2, ensure_ascii=False))
            else:
                print(f"Health: skills={rep.skills_checked} descChars={rep.total_description_chars} errors={len(rep.errors)} warnings={len(rep.warnings)}")
                for issue in rep.errors + rep.warnings:
                    print(f"  [{issue.severity.upper():7s}] {issue.code:22s} {issue.target}: {issue.message}")
            return 1 if (args.strict and rep.errors) else 0
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0
