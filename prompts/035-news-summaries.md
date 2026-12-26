# 035: AI news summaries that always show

Status: done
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
- [x] With Bonsai on Om's PC, all listed articles get a summary, with thinking on and off

## Completion report
- **Cause:** thoughts count as output, so with thinking on nothing was left for the summary. With it off, long answers were cut off at 600 tokens and thrown away.
- **Changed:** see the scope. No new packages, and no change to the database schema.
- **Tested:** ruff, mypy and pytest on Linux. GitHub's checks could not start (no free minutes), so the tests have not run on Windows.
- **With Bonsai on Om's PC, 15 real articles:** 15 of 15 summed up at the first try, with thinking on and off. Before: 0 of 15 and 14 of 15.
- **Read against the article (3):** nothing made up, but two left out nuances, such as "some" or "many". Summaries are shorter now, two of them under 170 characters plus points.
- **Not checked:** whether thinking breaks other agents too, whose limits are as small.
