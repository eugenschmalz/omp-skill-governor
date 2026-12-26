"""Deterministic, root-validated skill directory scanner."""

from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from collections.abc import Iterable

DRIFT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("classic_pi_home", re.compile(r"~/\.pi/")),
    ("jmunch", re.compile(r"\bjMunch\b|\bjmunch_")),
    ("web_read", re.compile(r"\bweb_read\b")),
    ("context7_legacy", re.compile(r"\bcontext7_")),
)

SKIP_DIR_NAMES = {".git", "__pycache__", ".venv", "node_modules", ".pytest_cache"}


@dataclass(frozen=True)
class SkillRecord:
    name: str
    folder: str
    root: str
    path: str
    is_symlink: bool
    skill_md_lines: int
    description: str
    description_chars: int
    script_files: int
    script_lines: int
    drift_hits: dict[str, int]
    drift_total: int
    fingerprint: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


@dataclass(frozen=True)
class ScanResult:
    skills: list[SkillRecord]
    broken_symlinks: list[str]
    duplicates: dict[str, list[str]]
    total_description_chars: int

    def to_dict(self) -> dict[str, object]:
        return {
            "skills": [s.to_dict() for s in self.skills],
            "broken_symlinks": self.broken_symlinks,
            "duplicates": self.duplicates,
            "total_description_chars": self.total_description_chars,
        }


def _parse_frontmatter(text: str) -> tuple[str, str]:
    """Extract name and description from YAML frontmatter without external deps."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return "", ""
    end_idx = -1
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx == -1:
        return "", ""

    fm_lines = lines[1:end_idx]
    name = ""
    desc = ""
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        m_name = re.match(r"^name\s*:\s*(.+?)\s*$", line)
        if m_name:
            name = _unquote(m_name.group(1))
            i += 1
            continue
        m_desc = re.match(r"^description\s*:\s*(.*?)\s*$", line)
        if m_desc:
            raw = m_desc.group(1)
            if raw in (">", "|", ">-", "|-"):
                parts: list[str] = []
                i += 1
                while i < len(fm_lines) and (fm_lines[i].startswith(" ") or fm_lines[i].startswith("\t") or fm_lines[i] == ""):
                    parts.append(fm_lines[i].strip())
                    i += 1
                desc = " ".join(p for p in parts if p)
                continue
            desc = _unquote(raw)
        i += 1
    return name, desc


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        inner = value[1:-1]
        if value[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner
    return value


def _is_within(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _hash_skill_dir(skill_dir: Path, allow_symlink_root: bool = True) -> tuple[str, int, int]:
    """Return (sha256_hex, script_files, script_lines) for a skill directory."""
    resolved_dir = skill_dir.resolve()
    digest = hashlib.sha256()
    script_files = 0
    script_lines = 0

    all_files: list[Path] = []
    for item in sorted(resolved_dir.rglob("*")):
        if any(part in SKIP_DIR_NAMES for part in item.relative_to(resolved_dir).parts):
            continue
        if item.is_symlink() and not item.exists():
            continue
        if item.is_file():
            if not allow_symlink_root and not _is_within(item, resolved_dir):
                continue
            all_files.append(item)

    for fpath in all_files:
        rel = fpath.relative_to(resolved_dir).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        try:
            data = fpath.read_bytes()
        except OSError:
            continue
        digest.update(data)
        digest.update(b"\0")
        if rel.startswith("scripts/") and fpath.suffix in {".py", ".sh", ".js", ".ts", ".mjs"}:
            script_files += 1
            script_lines += data.count(b"\n") + (1 if data and not data.endswith(b"\n") else 0)

    return digest.hexdigest(), script_files, script_lines


def scan_skills(roots: Iterable[str | Path], *, strict_root_containment: bool = False) -> ScanResult:
    """Scan one or more skill root directories and return deterministic inventory."""
    skills: list[SkillRecord] = []
    broken_symlinks: list[str] = []
    by_name: dict[str, list[str]] = {}

    for raw_root in roots:
        root_path = Path(raw_root).expanduser()
        if not root_path.exists():
            continue
        resolved_root = root_path.resolve()
        for entry in sorted(root_path.iterdir(), key=lambda p: p.name):
            if entry.name.startswith(".") or entry.name in SKIP_DIR_NAMES:
                continue
            if entry.is_symlink() and not entry.exists():
                broken_symlinks.append(str(entry))
                continue
            if strict_root_containment and not _is_within(entry, resolved_root):
                continue
            if not entry.is_dir():
                continue
            skill_md = entry / "SKILL.md"
            if not skill_md.is_file():
                continue
            try:
                text = skill_md.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue

            fm_name, desc = _parse_frontmatter(text)
            skill_name = fm_name or entry.name
            drift_hits: dict[str, int] = {}
            for label, pattern in DRIFT_PATTERNS:
                count = len(pattern.findall(text))
                if count:
                    drift_hits[label] = count
            fingerprint, script_files, script_lines = _hash_skill_dir(
                entry, allow_symlink_root=not strict_root_containment
            )
            rec = SkillRecord(
                name=skill_name,
                folder=entry.name,
                root=str(root_path),
                path=str(entry),
                is_symlink=entry.is_symlink(),
                skill_md_lines=len(text.splitlines()),
                description=desc,
                description_chars=len(desc),
                script_files=script_files,
                script_lines=script_lines,
                drift_hits=drift_hits,
                drift_total=sum(drift_hits.values()),
                fingerprint=fingerprint,
            )
            skills.append(rec)
            by_name.setdefault(skill_name, []).append(str(entry))

    duplicates = {k: v for k, v in sorted(by_name.items()) if len(v) > 1}
    total_desc = sum(s.description_chars for s in skills)
    return ScanResult(
        skills=skills,
        broken_symlinks=sorted(broken_symlinks),
        duplicates=duplicates,
        total_description_chars=total_desc,
    )
