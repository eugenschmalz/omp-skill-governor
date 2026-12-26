"""Read-only streaming JSONL telemetry over OMP session logs (skill:// reads only)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path


@dataclass(frozen=True)
class SkillTelemetry:
    name: str
    reads_30d: int
    reads_90d: int
    reads_total: int
    suggested_freq: int


@dataclass(frozen=True)
class TelemetryReport:
    files_scanned: int
    malformed_lines: int
    skills: dict[str, SkillTelemetry]
    promotion_candidates: list[str]
    dead_weight_candidates: list[str]

    def to_dict(self) -> dict[str, object]:
        return {
            "files_scanned": self.files_scanned,
            "malformed_lines": self.malformed_lines,
            "skills": {
                k: {
                    "reads_30d": v.reads_30d,
                    "reads_90d": v.reads_90d,
                    "reads_total": v.reads_total,
                    "suggested_freq": v.suggested_freq,
                }
                for k, v in sorted(self.skills.items())
            },
            "promotion_candidates": self.promotion_candidates,
            "dead_weight_candidates": self.dead_weight_candidates,
        }


def map_reads_to_freq(reads_30d: int) -> int:
    """Map 30-day real skill read count to Freq scale 1..5."""
    if reads_30d >= 15:
        return 5
    if reads_30d >= 7:
        return 4
    if reads_30d >= 3:
        return 3
    if reads_30d >= 1:
        return 2
    return 1


def _parse_timestamp(raw: object) -> float | None:
    if isinstance(raw, (int, float)):
        val = float(raw)
        if val > 1e12:
            return val / 1000.0
        if val > 1e8:
            return val
        return None
    if isinstance(raw, str) and raw.strip():
        try:
            text = raw.strip().replace("Z", "+00:00")
            return datetime.fromisoformat(text).timestamp()
        except ValueError:
            return None
    return None


def _extract_skill_name(path_value: str) -> str | None:
    if not path_value.startswith("skill://"):
        return None
    rest = path_value[len("skill://") :]
    # Strip :line-range and /subpath
    rest = rest.split(":", 1)[0]
    name = rest.split("/", 1)[0].strip()
    return name or None


def collect_telemetry(
    sessions_dir: str | Path,
    *,
    now_ts: float | None = None,
    known_skills: Iterable[str] = (),
    unscripted_skills: Iterable[str] = (),
    promotion_reads_30d: int = 5,
) -> TelemetryReport:
    """Scan OMP JSONL session logs read-only for toolCall read('skill://...') events."""
    root = Path(sessions_dir).expanduser()
    now = now_ts if now_ts is not None else datetime.now(UTC).timestamp()
    cutoff_30d = now - 30 * 86400
    cutoff_90d = now - 90 * 86400

    counts_30d: dict[str, int] = {}
    counts_90d: dict[str, int] = {}
    counts_total: dict[str, int] = {}
    files_scanned = 0
    malformed_lines = 0

    if root.exists():
        for jsonl_file in sorted(root.rglob("*.jsonl")):
            if not jsonl_file.is_file():
                continue
            files_scanned += 1
            try:
                with jsonl_file.open("r", encoding="utf-8", errors="replace") as fh:
                    for line in fh:
                        if "skill://" not in line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            malformed_lines += 1
                            continue
                        if not isinstance(obj, dict):
                            continue
                        msg = obj.get("message")
                        if not isinstance(msg, dict):
                            continue
                        content = msg.get("content")
                        if not isinstance(content, list):
                            continue
                        ts = _parse_timestamp(obj.get("timestamp")) or _parse_timestamp(msg.get("timestamp"))
                        for block in content:
                            if not isinstance(block, dict) or block.get("type") != "toolCall":
                                continue
                            if block.get("name") != "read":
                                continue
                            args = block.get("arguments")
                            if not isinstance(args, dict):
                                continue
                            raw_path = args.get("path")
                            if not isinstance(raw_path, str):
                                continue
                            skill_name = _extract_skill_name(raw_path)
                            if not skill_name:
                                continue
                            counts_total[skill_name] = counts_total.get(skill_name, 0) + 1
                            if ts is not None:
                                if ts >= cutoff_30d:
                                    counts_30d[skill_name] = counts_30d.get(skill_name, 0) + 1
                                if ts >= cutoff_90d:
                                    counts_90d[skill_name] = counts_90d.get(skill_name, 0) + 1
            except OSError:
                continue

    all_names = set(counts_total) | set(known_skills)
    skills: dict[str, SkillTelemetry] = {}
    for name in sorted(all_names):
        r30 = counts_30d.get(name, 0)
        r90 = counts_90d.get(name, 0)
        rtot = counts_total.get(name, 0)
        skills[name] = SkillTelemetry(
            name=name,
            reads_30d=r30,
            reads_90d=r90,
            reads_total=rtot,
            suggested_freq=map_reads_to_freq(r30),
        )

    unscripted_set = set(unscripted_skills)
    promotion = sorted(
        name for name in unscripted_set if counts_30d.get(name, 0) >= promotion_reads_30d
    )
    dead_weight = sorted(
        name for name in known_skills if counts_90d.get(name, 0) == 0
    )

    return TelemetryReport(
        files_scanned=files_scanned,
        malformed_lines=malformed_lines,
        skills=skills,
        promotion_candidates=promotion,
        dead_weight_candidates=dead_weight,
    )
