# 015: Dashboard to show the project with

Status: done
Branch: claude/project-thread-04hmu7
Milestone: M5

## Goal
Om wants to show the project on their resume, LinkedIn and other sites. The dashboard should look good, move, be simple to
understand, and explain the project: architecture, GitHub link and more. People will mostly see a picture or a short recording.

## Scope
- In:
  - An overview page: architecture, last seven days, safety, results, tools, roadmap, link to GitHub.
  - A new design for the lists and the page of a run, with a time line.
  - `harness --dashboard --fake`: made-up runs only, and a button that plays one.
- Out:
  - Scripts, a web framework, a chat page, putting the dashboard on the internet.

## Files
- New: `src/harness/api/dashboard/` (`overview.py`, `project.py`, `pictures.py`, `layout.py`, `demo.py`, `static/`), `docs/images/`
- Changed: the rest of `src/harness/api/dashboard/`, `cli.py`, `storage/history.py`, `storage/database.py`, `schemas/history.py`, docs, tests

## Acceptance
- [x] The first screen says what the project is and shows the architecture
- [x] Every page can be shown without real data, and the demo never opens `harness.db`
- [x] Nothing is loaded from the internet, no scripts, and stored text stays text
- [x] Light and dark, phone width, and no motion if the system asks for that
- [x] ruff, mypy, pytest green
- [ ] Tried on Om's PC

## Completion report
- **Changed:** the files listed above. No new packages. Two fonts with their licences are now part of the package.
- **Tested:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run pytest` in parts (631 passed, 1 skipped on
  Linux). Opened in Chromium with made-up runs: every page, light and dark, 1440, 1280 and 400 px wide, a run played live, and no request
  to another address.
- **Reviewed:** code-reviewer and security-auditor, nothing critical. Fixed from the reviews: the week's number of runs could differ
  from its columns, four sentences on the overview promised too much, and a run could stop updating between two agents.
- **Deferred:** a try on Om's PC. The link to GitHub opens for others only once the repository is public.
