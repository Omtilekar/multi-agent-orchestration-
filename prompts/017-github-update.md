# 017: GitHub update every morning

Status: in progress
Branch: claude/project-thread-90fayb
Milestone: V2 (GitHub), asked for early by Om

## Goal
Every morning at a time that Om sets, a page opens with what is new on GitHub and what waits for Om.

## Scope
- In:
  - A read-only GitHub connector with Om's own fine-grained token, kept in Windows Credential Manager.
  - `--github`, `--github-page`, `--github-daily TIME|off`, `--github-login`, `--github-logout`, and `--fake` for the first two.
- Out:
  - Questions about GitHub in the chat (needs the planner and new routing questions).
  - GitHub news in the email briefing.
  - Anything that writes to GitHub.

## Files
- New: `src/harness/connectors/github/`, `src/harness/connectors/credential_manager.py` (taken out of the Gmail connector),
  `src/harness/core/github_update.py`, `src/harness/core/daily.py`, `src/harness/api/github_page.py`,
  `src/harness/schemas/github.py`, ADR 0013, `docs/github-setup.md`, tests
- Changed: `src/harness/cli.py`, `src/harness/storage/tasks.py`, docs

## Acceptance
- [x] Only GET requests to api.github.com are possible
- [x] Tokens that are not fine-grained are refused
- [x] What could not be read is named, also on the page
- [x] No title from GitHub is in the logs or the database
- [ ] The daily start is kept by a real Windows Task Scheduler (CI on Windows)
- [x] ruff, mypy, pytest green
- [ ] An update from Om's own token, and a page on a real morning

## Completion report
- **Changed:** the files listed above. No new packages.
- **Tested:** ruff, mypy (also for Windows) and pytest on Linux, with made-up answers of GitHub. The searches and the check of
  workflow runs also ran against the real GitHub API for this repository, through the development container's own access.
- **Reviewed:** code-reviewer and security-auditor. Fixed from the reviews: news could be lost after a busy GitHub or a check that ran
  during the update, `--github-daily ""` asked about email, a broken `.env` kept `--github-logout` from deleting the token, and
  an old page stayed for good.
- **Also:** the overview of the dashboard now says that M4 is done, as the roadmap does. The tests on `main` failed on that.
- **Deferred:** questions about GitHub in the chat, and a first morning with Om's own token.
