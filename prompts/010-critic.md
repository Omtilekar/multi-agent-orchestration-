# 010: Critic loop

Status: done
Branch: claude/project-thread-ohc3wh
Milestone: M3

## Goal
Every answer is checked before the user sees it. Emails that give orders to an AI are flagged and never followed, and a
bad draft is tried again at most twice, then shipped with a warning (ADR 0008).

## Scope
- In: checks by code (shape, email numbers, categories, made-up numbers), withholding of emails with known orders to an AI, a
  critic agent that looks for other orders, a retry edge in the graph, and warnings in the output.
- Out: a critic for the news summaries, saved critic flags for a dashboard (M5).

## Files
- New: `src/harness/agents/critic.py`, `src/harness/core/injection.py`, `tests/unit/test_injection.py`, ADR 0008
- Changed: `src/harness/agents/flow.py`, `src/harness/connectors/gmail/tools.py`, `src/harness/schemas/`, tests, docs

## Acceptance
- [x] The seeded injection email is flagged, and its text reaches no model
- [x] At most two retries, then a warning
- [x] A failing critic agent does not lose the answer
- [x] ruff, mypy, pytest green
- [x] Bonsai finds an order in words that the rules do not know

## Completion report
- **Changed:** the files listed above.
- **Tested:** ruff, mypy and pytest, also in CI on Windows. Four rounds with Bonsai on Om's PC, on made-up mail only.
- **Reviewed:** code-reviewer and security-auditor. Fixed: honest mail that was withheld, disguised wordings, a failing
  synthesizer that lost the briefing, holes in the Markdown escaping, and emails that could be dropped without a trace.
- **Deferred:** the critic agent reads many emails in one prompt and could be steered itself (ADR 0008).
