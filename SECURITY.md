# Security Policy

## Scope

`omp-skill-governor` is a local, read-only-by-default Python 3.12+ CLI with zero external runtime dependencies.

- **No network egress:** the CLI never makes HTTP or socket requests.
- **No prompt logging or reading:** `telemetry` parses only `timestamp` and `arguments.path` (normalized to `skill://<name>`) from local JSONL session files; user prompts and assistant text are never read, stored, or printed.
- **Atomic opt-in writes:** files are written only when explicitly requested via `--write-baseline`, using temporary sibling files and atomic rename.

## Reporting a Vulnerability

Please report security issues privately via GitHub Security Advisories on this repository rather than opening a public issue. Include reproduction steps, affected version, and expected vs. observed behavior.
