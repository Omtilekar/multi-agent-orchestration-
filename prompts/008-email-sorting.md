# 008: Sort email better

Status: done
Branch: claude/project-thread-ohc3wh
Milestone: M1

## Goal
Marketing mail is no longer shown as `urgent` or `reply`, and the stated confidence fits how much mail was read. On Om's
first real run, a balance transfer offer, a "re-apply" notice and a prize survey were `urgent`, no-reply marketing was
`reply`, and confidence was `high` with 82 matching emails unread.

## Scope
- In:
  - Code works out who is behind an email: `person`, `automated`, `bulk` or `advertising`, from its headers and Gmail's
    own sorting. The model sees it.
  - Advertising cannot be `urgent` or `reply`. Bulk mail can only if it quotes a deadline that is in the email. The model
    gets another try, and on its last one code corrects the category.
  - A deadline that is not in the email is dropped.
  - Adverts no longer push other mail out of the reading limit, and unread adverts are counted apart.
  - Confidence is at most `medium` if mail was left out, and `low` if more was left out than read.
- Out: new dependencies, reading all mail in several rounds, learning from the user's corrections.

## Files
- New: `src/harness/agents/sorting.py`, `tests/unit/test_sorting.py`
- Changed: `src/harness/connectors/gmail/{message,real,tools,fake}.py`, `src/harness/agents/email.py`,
  `src/harness/schemas/`, `src/harness/cli.py`, the made-up inbox, tests, docs

## Acceptance
- [x] Made-up emails that copy the four patterns are in the test inbox
- [x] ruff, mypy, pytest green
- [x] Bonsai marks none of them `urgent` or `reply`

## Completion report
- **Changed:** the files listed above.
- **Tested:** ruff, mypy and pytest, also in CI on Windows. Four rounds with Bonsai on Om's PC, on made-up mail only.
- **Found in the trials:** without a tool the model never saw what the categories mean, so the briefing prompt now says it. Code
  makes mail urgent if its quoted deadline is today or tomorrow.
- **Deferred:** adverts without any header or label are sorted by the model alone. Not yet tried on the real inbox.
