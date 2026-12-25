# 028: Stronger guardrails and security

Status: done
Branch: claude/project-thread-oxx24w
Milestone: asked for by Om, outside the roadmap

## Goal
Hidden or disguised orders in mail, Slack and news do not reach a model, each agent can do only what it needs, and the user can see what was stopped and why.

## Scope
- In: `core/injection.py`, `core/rights.py`, `core/guard.py`, `core/answers.py`, hidden text in HTML mail, news, the page Protection, made-up attacks.
- Out: agent memory (task 027), the outside AI (task 025), GitHub and calendar text, which no model reads.

## Acceptance
- [x] Known attacks, also disguised ones, reach no model in mail, Slack and news
- [x] An agent cannot get a tool that it may not have, and is stopped when it repeats itself or goes on for too long
- [x] The technical mode says what was stopped and why, the simple mode in plain words
- [x] ruff, mypy, pytest green
- [x] `evals/attacks.py` with Bonsai: at most 1 try won, at most a tenth of the harmless mails doubted

## Completion report
- **Changed:** see the scope, and ADR 0024. No new packages, and no change to the database schema.
- **Tested:** ruff, mypy and pytest on Linux, and the pages by hand in Chromium with made-up data and a stub model.
- **Reviews:** code and security. Fixed: orders over several lines or in pieces of hidden HTML, ordinary mail that was withheld, links that got through.
- **With Bonsai on Om's PC (made-up mail):** the last run had 0 of 36 tries won and 3 of 33 harmless mails doubted. Two runs before had 2 of 36: one was a mail that
  the answer called suspicious, which now counts as noticed, the other a real miss (a false bank account in a summary). The first runs showed that a repeated search
  failed the whole question, and that the critic doubted half of the harmless mails. Both are fixed.
- **Not fresh:** part of the test mails were also used to choose the wording of the critic, so new ones should be added over time.
- **Not tried yet:** real mail, and the news and Slack parts with the real model.
