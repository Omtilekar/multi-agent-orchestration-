# 009: Daily briefing

Status: in progress
Branch: claude/project-thread-ohc3wh
Milestone: M1

## Goal
`uv run harness --briefing` writes a one-page Markdown briefing from the inbox.

## Scope
- In: a synthesizer agent for the opening lines, an ADK graph (email, critic, synthesizer), Markdown written by code, and
  one saved briefing per day, deleted with the other old records.
- Out: a schedule and a notification (M7), other sources than email, a file on disk.

## Files
- New: `src/harness/agents/{run,flow,synthesizer,markdown}.py`, `src/harness/schemas/briefing.py`,
  `src/harness/storage/briefings.py`, `tests/unit/test_briefing.py`
- Changed: `src/harness/agents/email.py`, `src/harness/core/{audit,retention}.py`, `src/harness/storage/database.py`,
  `src/harness/cli.py`, tests, docs

## Acceptance
- [x] A run on the same day replaces the saved briefing, and a made-up one is never saved
- [x] Text of an email cannot add headings, pictures or hidden links to the briefing
- [x] No email text in logs
- [x] ruff, mypy, pytest green
- [x] A briefing from the made-up inbox with Bonsai
- [ ] A briefing from the real inbox on Om's PC
