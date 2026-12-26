"""Ecosystem 'single organism' health gate: collisions, router budget, n-grams, drift, baseline."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass


from omp_skill_governor.scanner import ScanResult

STOPWORDS = {
    "use", "when", "for", "not", "the", "and", "with", "from", "that", "this",
    "into", "your", "only", "over", "after", "before", "about", "files", "code",
}


@dataclass(frozen=True)
class HealthIssue:
    severity: str  # "error" | "warning"
    code: str
    target: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class HealthReport:
    skills_checked: int
    total_description_chars: int
    errors: list[HealthIssue]
    warnings: list[HealthIssue]
    baseline_diff: dict[str, list[str]]

    def to_dict(self) -> dict[str, object]:
        return {
            "skills_checked": self.skills_checked,
            "total_description_chars": self.total_description_chars,
            "error_count": len(self.errors),
            "warning_count": len(self.warnings),
            "errors": [e.to_dict() for e in self.errors],
            "warnings": [w.to_dict() for w in self.warnings],
            "baseline_diff": self.baseline_diff,
        }


def _word_bigrams(text: str) -> set[tuple[str, str]]:
    tokens = [t for t in re.findall(r"[a-z0-9][a-z0-9_-]{2,}", text.lower()) if t not in STOPWORDS]
    if len(tokens) < 2:
        return set()
    return {(tokens[i], tokens[i + 1]) for i in range(len(tokens) - 1)}


def check_health(
    scan: ScanResult,
    *,
    baseline: dict[str, str] | None = None,
    max_desc_chars: int = 1024,
    target_desc_max: int = 420,
    overlap_jaccard_warn: float = 0.28,
) -> HealthReport:
    """Run deterministic ecosystem health checks across all scanned skills."""
    errors: list[HealthIssue] = []
    warnings: list[HealthIssue] = []

    for name, paths in scan.duplicates.items():
        errors.append(
            HealthIssue("error", "DUPLICATE_SKILL", name, f"Found {len(paths)} copies: {', '.join(paths)}")
        )

    for broken in scan.broken_symlinks:
        errors.append(HealthIssue("error", "BROKEN_SYMLINK", broken, "Symlink target does not exist"))

    bigrams_by_skill: dict[str, set[tuple[str, str]]] = {}

    for s in scan.skills:
        desc = s.description
        if not desc:
            errors.append(HealthIssue("error", "MISSING_DESCRIPTION", s.name, "Empty or missing YAML description"))
            continue
        if len(desc) > max_desc_chars:
            errors.append(
                HealthIssue("error", "DESCRIPTION_TOO_LONG", s.name, f"{len(desc)} chars > hard limit {max_desc_chars}")
            )
        elif len(desc) > target_desc_max:
            warnings.append(
                HealthIssue("warning", "DESCRIPTION_OVER_TARGET", s.name, f"{len(desc)} chars > target {target_desc_max}")
            )
        if "<" in desc or ">" in desc:
            errors.append(HealthIssue("error", "ANGLE_BRACKETS", s.name, "Description contains raw '<' or '>'"))
        if "not for" not in desc.lower():
            warnings.append(HealthIssue("warning", "MISSING_EXCLUSION", s.name, "Description has no 'Not for' exclusion"))
        if s.drift_total > 0:
            warnings.append(
                HealthIssue("warning", "CLASSIC_PI_DRIFT", s.name, f"Legacy drift markers: {s.drift_hits}")
            )
        if s.skill_md_lines > 500:
            warnings.append(
                HealthIssue("warning", "SKILL_MD_OVER_500", s.name, f"SKILL.md has {s.skill_md_lines} lines (>500)")
            )
        bigrams_by_skill[s.name] = _word_bigrams(desc)

    names = sorted(bigrams_by_skill)
    for i in range(len(names)):
        a = names[i]
        ba = bigrams_by_skill[a]
        if not ba:
            continue
        for j in range(i + 1, len(names)):
            b = names[j]
            bb = bigrams_by_skill[b]
            if not bb:
                continue
            inter = ba & bb
            union = ba | bb
            jacc = len(inter) / len(union) if union else 0.0
            if jacc >= overlap_jaccard_warn:
                warnings.append(
                    HealthIssue(
                        "warning",
                        "DESCRIPTION_OVERLAP",
                        f"{a} <-> {b}",
                        f"Bigram Jaccard={jacc:.2f} (shared={len(inter)})",
                    )
                )

    baseline_diff: dict[str, list[str]] = {"added": [], "removed": [], "modified": []}
    if baseline is not None:
        current = {s.name: s.fingerprint for s in scan.skills}
        baseline_diff["added"] = sorted(set(current) - set(baseline))
        baseline_diff["removed"] = sorted(set(baseline) - set(current))
        baseline_diff["modified"] = sorted(
            k for k in set(current) & set(baseline) if current[k] != baseline[k]
        )
        for mod in baseline_diff["modified"]:
            warnings.append(HealthIssue("warning", "BASELINE_MODIFIED", mod, "Package fingerprint changed since baseline"))

    return HealthReport(
        skills_checked=len(scan.skills),
        total_description_chars=scan.total_description_chars,
        errors=errors,
        warnings=warnings,
        baseline_diff=baseline_diff,
    )
