# omp-skill-governor

Zero-dependency Python 3.12+ CLI for **Oh My Pi (OMP)** skill ecosystems:

- **`scan`** — deterministic disk inventory (`SKILL.md` size, `scripts/` volume, frontmatter metrics, Classic-Pi drift markers, SHA-256 package fingerprints).
- **`telemetry`** — read-only JSONL parser over local OMP session logs (`read("skill://...")` counts over 30d/90d, Promotion Signals for unscripted hot skills, Dead-Weight Signals for unused skills). Never reads or prints prompt text.
- **`score`** — 3-step 80/20 determinism & economic ROI model ($D^*$ with 5% rounding and 4 architectural classes, objective $D_0$ levels `L0–L4`, `Eng_ROI` with volatility penalty, `OSS-First Gate` at `Build >= 3`, and Flywheel wave + topological `depends_on` ordering).
- **`health`** — ecosystem "single organism" gate (duplicate skill names, broken symlinks, router description length/ASCII/`Not for`/budget, n-gram overlap warnings, Classic-Pi drift, and SHA-256 baseline diff).

## Quick Start

```bash
PYTHONPATH=src python3 -m omp_skill_governor scan --skills-dir ~/.omp/agent/skills
PYTHONPATH=src python3 -m omp_skill_governor telemetry --sessions-dir ~/.omp/agent/sessions
PYTHONPATH=src python3 -m omp_skill_governor score --skills-dir ~/.omp/agent/skills --rubric examples/rubric.example.json
PYTHONPATH=src python3 -m omp_skill_governor health --skills-dir ~/.omp/agent/skills
```

## Verification

```bash
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
