# Contributing

Contributions are welcome. Keep changes focused, deterministic, and dependency-free.

## Development Rules

- **Python 3.12+ stdlib only:** do not add third-party runtime dependencies.
- **No personal data:** never commit personal paths, usernames, private skill names, or real session logs in `src/`, `tests/`, or `examples/`.
- **Tests required:** add synthetic `unittest` cases in `tests/` for every new behavior or edge case.

## Local Verification

```bash
python3 -m compileall -q src tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
```
