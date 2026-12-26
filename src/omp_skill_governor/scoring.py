"""3-step 80/20 determinism scoring, economic ROI, OSS-First Gate, and Flywheel ordering."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import asdict, dataclass
from typing import Any

from omp_skill_governor.scanner import SkillRecord
from omp_skill_governor.telemetry import SkillTelemetry

D0_LEVELS: dict[str, int] = {
    "L0": 10,
    "L1": 25,
    "L2": 45,
    "L3": 65,
    "L4": 85,
}

VALID_IMPL_MODES = {"wrap-oss", "custom-stdlib", "custom-heavy"}

DEFAULT_WEIGHTS = {
    "mech": 0.35,
    "risk": 0.25,
    "waste": 0.20,
    "stability": 0.20,
}

DEFAULT_THRESHOLDS = {
    "script_go_roi": 0.45,
    "light_script_roi": 0.25,
    "min_delta_d": 15,
    "oss_gate_min_build": 3,
    "omp_refresh_max_lines": 300,
}


@dataclass(frozen=True)
class ScoredSkill:
    name: str
    d_star: int
    l_star: int
    tier: str
    d0_level: str
    d0: int
    delta_d: int
    freq: int
    freq_source: str
    benefit: float
    cost: float
    eng_roi: float
    verdict: str
    impl_mode: str
    oss_gate_required: bool
    omp_refresh: bool
    drift_total: int
    skill_md_lines: int
    leverage: int
    wave: int
    wave_label: str
    depends_on: list[str]

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _check_num(val: Any, name: str, lo: float, hi: float) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"Field '{name}' must be a number, got {type(val).__name__}")
    f = float(val)
    if not math.isfinite(f) or f < lo or f > hi:
        raise ValueError(f"Field '{name}' must be in [{lo}, {hi}], got {val}")
    return f


def round_to_5(value: float) -> int:
    rounded = int(5 * round(value / 5.0))
    return max(10, min(90, rounded))


def classify_tier(d_star: int) -> str:
    if d_star >= 75:
        return "80/20 (Script-First)"
    if d_star >= 55:
        return "65/35 (Script-Assisted)"
    if d_star >= 35:
        return "45/55 (Structured-Hybrid)"
    return "20/80 (LLM-Native)"


def _topo_sort(items: list[ScoredSkill]) -> list[ScoredSkill]:
    """Topological sort within a wave using depends_on; raises ValueError on cycles."""
    by_name = {s.name: s for s in items}
    in_degree: dict[str, int] = {s.name: 0 for s in items}
    dependents: dict[str, list[str]] = {s.name: [] for s in items}

    for s in items:
        for dep in s.depends_on:
            if dep in by_name:
                in_degree[s.name] += 1
                dependents[dep].append(s.name)

    def sort_key(name: str) -> tuple[float, int, int, str]:
        s = by_name[name]
        return (-s.eng_roi, -s.leverage, -s.drift_total, s.name)

    ready = deque(sorted((n for n, deg in in_degree.items() if deg == 0), key=sort_key))
    ordered: list[ScoredSkill] = []
    while ready:
        curr = ready.popleft()
        ordered.append(by_name[curr])
        newly_ready: list[str] = []
        for nxt in dependents[curr]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                newly_ready.append(nxt)
        if newly_ready:
            combined = sorted(list(ready) + newly_ready, key=sort_key)
            ready = deque(combined)

    if len(ordered) != len(items):
        cyclic = sorted(n for n, deg in in_degree.items() if deg > 0)
        raise ValueError(f"Cyclic depends_on detected among skills: {', '.join(cyclic)}")
    return ordered


def score_skills(
    rubric: dict[str, Any],
    scanned: dict[str, SkillRecord] | None = None,
    telemetry: dict[str, SkillTelemetry] | None = None,
) -> list[ScoredSkill]:
    """Compute 3-step determinism, economic ROI, OSS-First Gate, and Flywheel order."""
    if not isinstance(rubric, dict) or not isinstance(rubric.get("skills"), dict):
        raise ValueError("Rubric must be a JSON object with a 'skills' mapping.")

    weights = {**DEFAULT_WEIGHTS, **(rubric.get("weights") or {})}
    w_sum = sum(_check_num(weights[k], f"weights.{k}", 0.0, 1.0) for k in ("mech", "risk", "waste", "stability"))
    if abs(w_sum - 1.0) > 1e-6:
        raise ValueError(f"Rubric weights must sum to 1.0, got {w_sum:.4f}")

    thresholds = {**DEFAULT_THRESHOLDS, **(rubric.get("thresholds") or {})}
    script_go_roi = _check_num(thresholds["script_go_roi"], "thresholds.script_go_roi", 0.0, 10.0)
    light_script_roi = _check_num(thresholds["light_script_roi"], "thresholds.light_script_roi", 0.0, 10.0)
    min_delta_d = int(_check_num(thresholds["min_delta_d"], "thresholds.min_delta_d", 0, 80))
    oss_gate_min_build = int(_check_num(thresholds["oss_gate_min_build"], "thresholds.oss_gate_min_build", 1, 5))
    max_lines = int(_check_num(thresholds["omp_refresh_max_lines"], "thresholds.omp_refresh_max_lines", 50, 2000))

    scanned = scanned or {}
    telemetry = telemetry or {}
    results: list[ScoredSkill] = []

    for name, cfg in rubric["skills"].items():
        if not isinstance(cfg, dict):
            raise ValueError(f"Skill '{name}' config must be an object.")
        mech = _check_num(cfg.get("mech"), f"{name}.mech", 0, 5)
        risk = _check_num(cfg.get("risk"), f"{name}.risk", 0, 5)
        waste = _check_num(cfg.get("waste"), f"{name}.waste", 0, 5)
        vol = _check_num(cfg.get("vol"), f"{name}.vol", 0, 5)
        build = _check_num(cfg.get("build"), f"{name}.build", 1, 5)
        leverage = int(_check_num(cfg.get("leverage", 1), f"{name}.leverage", 1, 5))

        impl_mode = str(cfg.get("impl_mode", "custom-stdlib"))
        if impl_mode not in VALID_IMPL_MODES:
            raise ValueError(f"Skill '{name}' has invalid impl_mode '{impl_mode}'")

        d0_level = str(cfg.get("d0_level", "L1"))
        if d0_level not in D0_LEVELS:
            raise ValueError(f"Skill '{name}' has invalid d0_level '{d0_level}'")
        d0 = D0_LEVELS[d0_level]

        # Frequency: prefer live telemetry if present with reads > 0, else rubric fallback
        tel = telemetry.get(name)
        if tel is not None and tel.reads_30d > 0 and not cfg.get("force_rubric_freq", False):
            freq = tel.suggested_freq
            freq_source = f"telemetry({tel.reads_30d}/30d)"
        else:
            freq = int(_check_num(cfg.get("freq", 1), f"{name}.freq", 1, 5))
            freq_source = "rubric"

        raw_d = 10.0 + 80.0 * (
            weights["mech"] * mech
            + weights["risk"] * risk
            + weights["waste"] * waste
            + weights["stability"] * (5.0 - vol)
        ) / 5.0
        d_star = round_to_5(raw_d)
        delta_d = max(0, d_star - d0)

        benefit = (delta_d / 100.0) * max(freq, 0.9 * risk, 0.8 * waste)
        cost = build + 0.6 * vol
        eng_roi = round(benefit / cost, 3)

        if mech <= 1 or d_star <= 35 or delta_d < min_delta_d:
            verdict = "TEXT-ONLY"
        elif eng_roi >= script_go_roi:
            verdict = "SCRIPT-GO"
        elif eng_roi >= light_script_roi:
            verdict = "LIGHT-SCRIPT"
        else:
            verdict = "TEXT-ONLY"

        oss_gate = verdict != "TEXT-ONLY" and build >= oss_gate_min_build

        rec = scanned.get(name)
        drift_total = rec.drift_total if rec else 0
        md_lines = rec.skill_md_lines if rec else 0
        omp_refresh = drift_total > 0 or md_lines > max_lines

        depends_on = [str(d) for d in (cfg.get("depends_on") or [])]

        if leverage == 5:
            wave, wave_label = 0, "Wave 0: Meta-Flywheel"
        elif omp_refresh and (leverage >= 3 or freq >= 4):
            wave, wave_label = 1, "Wave 1: Core/Hot Refresh"
        elif verdict != "TEXT-ONLY" or omp_refresh:
            wave, wave_label = 2, "Wave 2: Mixed ROI Queue"
        else:
            wave, wave_label = 3, "Wave 3: Maintain/Defer"

        results.append(
            ScoredSkill(
                name=name,
                d_star=d_star,
                l_star=100 - d_star,
                tier=classify_tier(d_star),
                d0_level=d0_level,
                d0=d0,
                delta_d=delta_d,
                freq=freq,
                freq_source=freq_source,
                benefit=round(benefit, 3),
                cost=round(cost, 3),
                eng_roi=eng_roi,
                verdict=verdict,
                impl_mode=impl_mode,
                oss_gate_required=oss_gate,
                omp_refresh=omp_refresh,
                drift_total=drift_total,
                skill_md_lines=md_lines,
                leverage=leverage,
                wave=wave,
                wave_label=wave_label,
                depends_on=depends_on,
            )
        )

    # Sort by wave, then topological sort within each wave
    final: list[ScoredSkill] = []
    for wave_num in (0, 1, 2, 3):
        bucket = [r for r in results if r.wave == wave_num]
        if bucket:
            final.extend(_topo_sort(bucket))
    return final
