# 019: Home page with cards

Status: in progress
Branch: claude/project-thread-ct02ul
Milestone: asked for by Om, outside the roadmap

## Goal
One page keeps Om up to date without opening each app: cards for mail, AI news, GitHub and Slack, in the design that Om picked
(design 1 of five pictures, "Card wall with side panel").

## Scope
- In: `harness --home`, with `--fake`; important mails marked; a mail opens with a summary and a reply draft to change and copy;
  pages for mails, news, GitHub and Slack; an empty fifth card.
- Out: what the fifth card shows, summaries of Slack and GitHub, a start with Windows, anything that sends.

## Files
- New: `src/harness/api/home/`, `src/harness/agents/summary.py`, ADR 0015, tests
- Changed: `src/harness/cli.py`, `src/harness/api/dashboard/server.py` (one server for both pages), `src/harness/agents/flow.py`,
  `src/harness/agents/reply.py`, `src/harness/api/github_page.py`, `src/harness/schemas/email.py`, docs

## Acceptance
- [x] An app that fails or is not connected does not hide the others
- [x] No text of an email, message or draft is in the database, the logs or an address
- [x] No model reads an email with a known order to an AI
- [ ] ruff, mypy, pytest green
- [ ] Tried with Bonsai and made-up mail on Om's PC
- [ ] A first real morning

## Completion report
