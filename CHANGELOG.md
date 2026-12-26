# Changelog

All notable changes to `omp-skill-governor` are documented in this file.

## [0.1.0] - 2026-12-26

### Added
- `scan`: deterministic skill directory inventory (`SKILL.md` lines, `scripts/` counts, YAML frontmatter parsing without external dependencies, legacy drift detection, SHA-256 package fingerprints, optional atomic `--write-baseline`).
- `telemetry`: read-only streaming JSONL parser over local OMP session logs for 30d/90d `skill://` read counts, Promotion Signals, and Dead-Weight Signals.
- `score`: 3-step 80/20 determinism model (`D*` rounded to 5% with 4 tiers, `L0–L4` objective `D0`, `Eng_ROI` with volatility penalty, `mech <= 1` `TEXT-ONLY` guard, `OSS-First Gate` at `Build >= 3`, Flywheel waves + topological `depends_on` sort with cycle detection).
- `health`: ecosystem "single organism" checks (duplicate skill names, broken symlinks, router description length/ASCII/`Not for`/budget, bigram Jaccard overlap warnings, legacy drift, optional SHA-256 baseline diff).
- Zero-dependency `unittest` suite on synthetic fixtures and GitHub Actions CI workflow (`.github/workflows/ci.yml`).
