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
- [x] CI installs the file on Windows, opens the made-up page through the icon, updates and uninstalls it
- [x] A second click on the icon shows the page again
- [x] An update keeps data and settings
- [x] The page installs Ollama and the model, suggests one that fits the PC, and shows the progress (with a stand-in for Ollama)
- [x] ruff, mypy, pytest green
- [ ] Tried on Om's PC, with the real Ollama

## Completion report
- **Changed:** the files listed above, `api/home/engine.py`, `core/hardware.py`, `llm/choices.py` and the Profile page. No new Python packages, no new permissions.
- **Tested:** ruff, mypy and pytest. On a Windows machine of GitHub: install, icon, second click, quit, update while open, uninstall, all with made-up data.
- **Reviewed:** code-reviewer and security-auditor. Fixed from the reviews: the setup did not wait until the app had closed, an update could switch the start with
  Windows on again, packages of another Python on the PC could be loaded, a failed sign-out at uninstall was silent, and Ollama models that pass prompts on counted.
- **Deferred:** a run with the real Ollama and winget, the yes-branch of the uninstaller by hand, measuring the 2b, 4b and 27b models, signing, a place to download it.
