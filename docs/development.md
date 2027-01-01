# Development guide

## Setup (Windows, PowerShell)
1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then `uv python install 3.12`.
2. Install [Ollama](https://ollama.com) and pull the chosen model (see `bench/`).
3. `uv sync` then `uv run pre-commit install`.
4. `copy .env.example .env` and adjust. A variable set in the shell wins over the file.

## Daily loop (Claude Code)
1. `/start-task` writes `prompts/NNN-slug.md` and creates `task/NNN-slug`. Approve the prompt.
2. Explore and plan in plan mode (Shift+Tab); `/plan-feature` for anything over 2 files.
3. Build with tests. Hooks format each Python file and block access to personal data.
4. `/finish-task` runs checks, reviewers, the completion report, progress.md and one commit.
5. `git push -u origin HEAD`, open a PR, merge when CI is green.

## Checks
| What | Command |
| --- | --- |
| Tests (fakes) | `uv run pytest` |
| Real Gmail (after `harness --login`) | `uv run pytest -m integration -s` |
| Real Ollama | `uv run pytest -m ollama` |
| Lint + format | `uv run ruff check --fix .` and `uv run ruff format .` |
| Types | `uv run mypy` |
| Everything | `uv run pre-commit run --all-files` |

The evals in `evals/` need Ollama too. Their commands and last results are in [results.md](results.md): update that page after each run that counts.

## The setup file for Windows
`packaging/windows/build.ps1` makes `dist/My-day-setup.exe` with Inno Setup. CI does the same for each pull request that changes it (workflow **Windows setup file**):
it installs the file, opens the made-up page, updates and uninstalls it. The file is then at the end of the page of that run, for 14 days.
Never run `try-setup.ps1` on your own PC. The guide for users is [install.md](install.md).

## Releases
Semver tags (`v0.1.0` at the end of M0). Move `[Unreleased]` in CHANGELOG.md under the new version.
