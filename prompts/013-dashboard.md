# 013: Local dashboard

Status: in progress
Branch: claude/project-thread-04hmu7
Milestone: M5

## Goal
`uv run harness --dashboard` opens a page in the browser that shows what the harness did: runs, tasks, every tool and model
call, and what the critic flagged. It works on this PC only, and everything of the last 7 days can be found by search.

## Scope
- In:
  - Four lists (runs, tasks, calls, critic flags) with search, period and status, and a page per run.
  - A table `critic_flags`, because so far only saved briefings kept what the critic found.
  - A read-only connection to the database.
- Out:
  - Starting or stopping runs, chat (M4), showing briefings, live updates.

## Files
- New: `src/harness/api/dashboard/`, `src/harness/storage/history.py`, `src/harness/schemas/history.py`, ADR 0010,
  `tests/unit/test_history.py`, `tests/unit/test_dashboard.py`
- Changed: `cli.py`, `agents/flow.py`, `agents/run.py`, `core/audit.py`, `storage/`, `schemas/`, docs

## Acceptance
- [x] Every run and tool call of the last 7 days is listed and can be searched
- [x] Only this PC can open it, and only with the link that the command prints
- [x] The page loads nothing from the internet and runs no scripts
- [x] Text from emails cannot add markup, links or pictures
- [x] Search words do not end up in the browser history or in logs
- [x] ruff, mypy, pytest green
- [ ] Tried on Om's PC

## Completion report
- **Changed:** the files listed above. No new packages (ADR 0010).
- **Tested:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run pytest` (541 passed, 1 skipped on
  Linux). Also opened in Chromium with 60 made-up runs: search, Back, Reload, dark mode, and no request to another address.
- **Reviewed:** code-reviewer and security-auditor. Fixed from the reviews: another local program could have received the key
  through the browser's cookies, an odd cookie of another program locked the user out, many open pages could make a running
  harness lose records, old open tasks could not be found by the status they show, and a withheld email was not on record if
  the run failed later.
- **Deferred:** a try on Om's PC with the real database. Sender and subject of a flagged email show only for saved briefings,
  because storing them for questions too would keep more personal data.
