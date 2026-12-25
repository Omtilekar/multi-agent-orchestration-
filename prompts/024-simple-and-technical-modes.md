# 024: Simple and technical modes

Status: done, waiting for a try on the PC
Branch: claude/project-thread-wz14b4
Milestone: asked for by Om, outside the roadmap

## Goal
People without technical knowledge see only their day. Technical people switch on a mode that also shows what the agents do and has more options.

## Scope
- In: the switch on the Profile page, an Agents tab with the pages of the dashboard, thinking and context length, errors in plain words.
- Out, in other threads: installing Ollama, picking a model, Google Calendar.

## Files
- New: `api/home/{agents,technical,words}.py`, `agents.css`, `schemas/technical.py`, ADR 0020, tests
- Changed: `api/dashboard/{app,layout,pages,overview}.py` (addresses), `api/home/{app,desk,pages,profile}.py`, `storage/history.py`, `cli.py`, docs

## Acceptance
- [x] It starts simple, and the choice is kept
- [x] The simple mode has no agent page and no technical words in errors
- [x] An agent at work is shown as running
- [x] The options count from the next run on, and only in the technical mode
- [x] ruff, mypy, pytest green
- [ ] Thinking and a longer context tried with Bonsai

## Completion report
- **Changed:** the files listed above. No new packages, no new permissions, no new table.
- **Tested:** ruff, mypy and pytest on Linux with a stub model and made-up data, and the pages in Chromium in both colors and at phone size.
- **Reviewed:** code-reviewer. Fixed from the review: a missing model told the user to restart the PC, GitHub updates pushed the runs of the agents out of the
  list, a busy database gave an error page, and saved options hid later changes in `.env`.
- **Known limits:** a problem keeps the words of the mode in which it happened until the next try. An open reply draft keeps its options.
