# 0004. uv for Python and dependency management

- Status: Accepted
- Date: 2026-12-21

## Context
We need reproducible installs on Windows for Om and future users, a lockfile, and fast CI.

## Decision
Use uv: `pyproject.toml` + committed `uv.lock`, Python pinned in `.python-version` (3.12).
All commands run as `uv run ...`.

## Consequences
- One tool installs Python, creates the venv and locks dependencies.
- Contributors need uv installed (one command on Windows).
