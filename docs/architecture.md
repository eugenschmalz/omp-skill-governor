# Architecture

`omp-skill-governor` separates disk inspection, session telemetry, economic/determinism scoring, and ecosystem health into four cohesive stdlib-only modules orchestrated by `cli.py`.

## Module Boundaries

| Module | Responsibility | Side Effects |
|---|---|---|
| `scanner.py` | Discovers skill directories across configured roots, parses YAML frontmatter (`name`, `description`), counts `SKILL.md`/`scripts/` lines, detects legacy drift markers, computes SHA-256 fingerprints. | Read-only |
| `telemetry.py` | Streams local OMP `*.jsonl` session logs, extracts only `timestamp` and `toolCall` `read("skill://...")` targets, aggregates 30d/90d counts, emits Promotion & Dead-Weight signals. | Read-only |
| `scoring.py` | Applies the 3-step 80/20 model (`D*`, `D0`, `Eng_ROI`, `OSS-First Gate`, `mech <= 1` guard) and orders skills by Flywheel wave + Kahn topological sort over `depends_on`. | Pure function |
| `health.py` | Evaluates pool-wide invariants: duplicate names, broken symlinks, router description limits/exclusions, bigram Jaccard overlap, legacy drift, and SHA-256 baseline diff. | Pure function |
| `cli.py` | `argparse` entrypoint (`scan`, `telemetry`, `score`, `health`), JSON/table formatting, and atomic `--write-baseline` persistence. | Opt-in atomic write |

## Privacy & Portability

- All skill roots, session paths, and rubric configs are supplied via CLI flags or safe defaults (`~/.omp/agent/skills`, `~/.agents/skills`, `~/.omp/agent/sessions`).
- No personal paths, usernames, or private rubrics live inside the repository.
