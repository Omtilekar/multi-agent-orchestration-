# 022: Setup for everyone

Status: in progress
Branch: claude/project-thread-coezlp
Milestone: asked for by Om, outside the roadmap

## Goal
People who are not technical install and open the home page on their own PC without a terminal.

## Scope
- In: one setup file, a desktop icon, "open when Windows starts", one copy at a time, installing Ollama and the model from the page.
- Out: connecting accounts from the page and the Profile page (another task), signing the setup file, automatic updates, a shared Google app
  (Om chose that each person makes their own).

## Files
- New: `packaging/windows/`, `.github/workflows/installer.yml`, `src/harness/start.py`, `src/harness/core/one_copy.py`,
  `src/harness/core/windows_start.py`, `src/harness/llm/setup.py`, `docs/install.md`, ADR 0018, tests
- Changed: `src/harness/cli.py`, docs

## Acceptance
- [ ] CI installs the file on Windows, opens the made-up page through the icon, updates and uninstalls it
- [ ] A second click on the icon shows the page again
- [ ] An update keeps data, settings and sign-ins
- [ ] The page installs Ollama and the model, and shows the progress
- [ ] ruff, mypy, pytest green
- [ ] Tried on Om's PC, with the real Ollama

## Completion report
Open.
