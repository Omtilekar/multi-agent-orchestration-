# 034: Project tab

Status: done
Branch: claude/project-thread-mmeuk0 (with task 031, whose numbers it shows)
Milestone: asked for by Om, outside the roadmap

## Goal
A tab in the menu of the home page that shows the whole project, from the architecture to the comparison of models and inference engines.

## Scope
- In: `harness.api.home.project` with five pages: architecture, models, engines, test results, how it was built.
- Out: the overview of `--dashboard`, new measurements, and the news summaries (another task).

## Acceptance
- [x] The tab is there in the simple and the technical mode
- [x] Every number equals the benchmark files, checked by a test
- [x] No scripts, nothing of the user's, no model call
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** see the scope. The table of the agents comes from `core/rights.py`, so it cannot go stale. No new packages.
- **Looked at** in Chromium with made-up data, light and dark, wide and as narrow as a phone.
- **Not done:** the results of `docs/results.md` that are not in the benchmark files (meetings, reply drafts, finding older chats).
