# 035: AI news summaries that always show

Status: in progress
Branch: claude/project-thread-nrc579
Milestone: asked for by Om, outside the roadmap

## Goal
Opening a headline shows a summary, also if the model writes too much or if thinking is switched on.

## Scope
- In: `agents/news.py`, one sentence next to the option for thinking.
- Out: the page itself, the outside AI, and the limits of the other agents.

## Acceptance
- [x] The model does not think about news, whatever the option says
- [x] An answer that was cut off is shown up to its last whole sentence or point, with a note
- [x] ruff, mypy, pytest green
- [ ] With Bonsai on Om's PC, all listed articles get a summary, with thinking on and off
