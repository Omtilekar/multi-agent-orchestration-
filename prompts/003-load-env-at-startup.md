# 003: Load .env at startup

Status: done
Branch: claude/project-thread-vemsdg
Milestone: M0

## Goal
Settings live in one gitignored `.env` file. An entry point calls `harness.env.load_env()` once at
startup, and `HARNESS_MODEL` no longer has to be set by hand in each shell.

## Scope
- In:
  - `load_env()`: reads `.env` from the project root into the process environment.
  - A variable already set in the shell wins over the file. An empty one counts as unset, as in
    `LlmSettings.from_env()`.
  - Only `HARNESS_*` and `OLLAMA_API_BASE` are taken from the file, so it cannot switch on a proxy,
    a cloud key or a LiteLLM option.
  - Problems are reported by line number only, never with the line's text.
  - The manual Ollama test loads `.env`, so it runs without shell setup.
- Out:
  - A command to start the harness. None exists yet; the first one (M1) calls `load_env()` first.
  - Using the data, log and secrets folder settings (the tasks that need them).
  - New dependencies. `python-dotenv` is installed only because other packages need it, and it would
    load every variable in the file.

## Files
- New: `src/harness/env.py`, `tests/unit/test_env.py`
- Changed: `src/harness/llm/settings.py` (error text), `tests/integration/test_ollama_agent.py`,
  `.env.example`, `docs/architecture.md`, `docs/development.md`, `progress.md`, `CHANGELOG.md`

## Plan
1. Tests first, on made-up files in a temporary folder. Unit tests never read the real `.env`.
2. Add the loader, then use it in the manual Ollama test.
3. Add the two missing variable names to `.env.example` and update the docs.

## Acceptance
- [x] A model name in the file reaches `LlmSettings.from_env()`
- [x] A shell variable wins over the file, and a missing file is not an error
- [x] Other variables in the file are ignored
- [x] Values and names from the file never appear in logs or errors
- [x] Every line of `.env.example` loads
- [x] ruff, mypy, pytest green
- [ ] `uv run pytest -m ollama` answers on Om's machine with no shell variable (manual)

## Completion report
- **Changed:** the files listed above.
- **Tested:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, and `uv run pytest`
  (148 passed, Linux; CI also runs Windows).
- **Reviewed:** code-reviewer and security-auditor, no Critical findings. Both warnings fixed: a value
  with leftover text between quotes loaded silently, and pytest's failure output showed the raw line.
- **Deferred:**
  - The manual Ollama check needs Om's machine and `.env`.
  - No command starts the harness yet, so only the manual Ollama test calls `load_env()`.
  - `bench/` does not use `.env`.
