# omp-skill-governor

Zero-dependency Python 3.12+ CLI for **Oh My Pi (OMP)** skill ecosystems: deterministic 80/20 scoring, read-only session telemetry, and pool-wide health checks.

## Compatibility

- **Runtime:** Python 3.12+ (standard library only, zero external dependencies).
- **Platforms:** Linux, macOS, and Windows.
- **Agents:** OMP-first defaults (`~/.omp/agent/skills`, `~/.agents/skills`, `~/.omp/agent/sessions`); works with Classic Pi or any skill directory layout via repeatable `--skills-dir` and `--sessions-dir` flags.

## Why Use This vs. Manual or LLM-Only Audits

| Dimension | Manual / LLM-Only Audit | `omp-skill-governor` |
|---|---|---|
| Token cost per full-pool check | High (reads 50+ `SKILL.md` files into context) | **0 LLM tokens** (local Python stdlib) |
| Runtime on 50+ skills + 150 session logs | Minutes | **~1 second** |
| Usage frequency (`Freq`) | Guessed from memory | **Measured** from local `skill://` read logs (30d/90d) |
| Determinism vs. LLM prioritization | Ad-hoc / subjective | **Reproducible** 3-step formula (`D*`, `Eng_ROI`, `OSS-First Gate`, Flywheel DAG) |
| Background overhead | N/A or daemon watcher | **0 idle CPU/RAM** (strictly on-demand CLI) |

## Commands

```bash
# 1. Deterministic disk inventory (+ optional SHA-256 baseline)
PYTHONPATH=src python3 -m omp_skill_governor scan --skills-dir ~/.omp/agent/skills

# 2. Read-only 30d/90d skill:// usage telemetry (never reads prompt text)
PYTHONPATH=src python3 -m omp_skill_governor telemetry --sessions-dir ~/.omp/agent/sessions

# 3. 3-step 80/20 scoring + Eng_ROI + OSS-First Gate + Flywheel wave order
PYTHONPATH=src python3 -m omp_skill_governor score --skills-dir ~/.omp/agent/skills --rubric examples/rubric.example.json

# 4. Pool-wide "single organism" health gate
PYTHONPATH=src python3 -m omp_skill_governor health --skills-dir ~/.omp/agent/skills --strict
```

Every subcommand supports `--json` for machine-readable output.

## Documentation & Trust Pack

- [Architecture](docs/architecture.md)
- [Changelog](CHANGELOG.md)
- [Contributing](CONTRIBUTING.md)
- [Security Policy](SECURITY.md)
- [License (MIT)](LICENSE)

## Verification

```bash
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
