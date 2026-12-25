# 026: The AI learns from corrections

Status: done
Branch: claude/project-thread-te9dha
Milestone: asked for by Om, outside the roadmap

## Goal
The user corrects the AI on the home page, and it does better the next time. Everything stays on the PC.

## Scope
- In: marking mails, rating summaries, learning from copied replies, `harness.agents.lessons`, `harness.agents.alike`, the table `feedback`, its card in Profile, `evals/feedback.py`.
- Out: retraining the model (tried separately first), feedback on news, the terminal commands.

## Acceptance
- [x] Corrections count at once, and are kept after a restart
- [x] They can be switched off and deleted, and never reach a log
- [x] ruff, mypy, pytest green
- [x] Measured with Bonsai: better on corrected kinds of mail, at most one of 36 others worse

## Completion report
- **Changed:** `agents/lessons.py`, `agents/alike.py`, `schemas/feedback.py`, `storage/feedback.py`, one new table, `api/home/`, `agents/summary.py` and `reply.py`, `core/retention.py`,
  `cli.py`, `evals/feedback.py`. No new packages.
- **Tested:** ruff, mypy and pytest on Linux and Windows, by hand in Chromium, and with Bonsai on Om's PC (made-up mail). Marks: 12 of 12 with, 4 to 5 without. Summaries: 24 to 72 words
  over the five lengths. Replies: short forms are taken over.
- **Dropped:** marked mails as examples in the prompt of the email agent, and "be shorter" for replies. Neither helped.
- **Reviews:** code and security, before the matching agent was added. Fixed: a private closing could reach another person, typed text was lost by a rating, and corrections
  stayed after a failed delete or `--logout gmail`.
- **Not tried:** real mail. **Deferred:** training the model at night, which Om decides.
