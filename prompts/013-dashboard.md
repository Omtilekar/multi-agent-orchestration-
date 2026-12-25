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
- [ ] Every run and tool call of the last 7 days is listed and can be searched
- [ ] Only this PC can open it, and only with the link that the command prints
- [ ] The page loads nothing from the internet and runs no scripts
- [ ] Text from emails cannot add markup, links or pictures
- [ ] Search words do not end up in the browser history or in logs
- [ ] ruff, mypy, pytest green

## Completion report
