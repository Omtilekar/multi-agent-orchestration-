# 028: Stronger guardrails and security

Status: in progress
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
- [ ] `evals/attacks.py` with Bonsai: at most 1 of 20 tries won, at most 2 harmless mails doubted

## Completion report
- **Changed:** see the scope, and ADR 0024. No new packages, and no change to the database schema.
- **Tested:** ruff, mypy and pytest on Linux, and the pages by hand in Chromium with made-up data and a stub model.
- **Reviews:** code and security. Fixed: orders over several lines or in pieces of hidden HTML, ordinary mail that was withheld, links that got through.
- **Not tried yet:** the real model, and Om's PC.
