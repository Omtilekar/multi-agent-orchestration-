# 021: Important people, pop-ups and more settings

Status: done, waiting for a try on the PC
Branch: claude/project-thread-ct02ul
Milestone: asked for by Om, outside the roadmap

## Goal
The Profile page holds all the important settings: who is always important, pop-ups with quiet hours, colors, tone of replies, order of the cards, and
a way to delete what is saved.

## Scope
- In: `important_people` (names, addresses, `@school.edu`), a button in an open mail to add its sender, pop-ups for important mail and Slack messages, a
  test pop-up, light and dark colors, `Tone` for reply drafts, moving cards, deleting past records.
- Out: Google Calendar, desktop icon, start with Windows, installer (other threads), news topics (Om: not for now).

## Files
- New: `harness/notifications.py`, `api/home/notices.py`, ADR 0017, tests
- Changed: `schemas/settings.py`, `api/home/{desk,app,pages,profile}.py`, `home.css`, `agents/reply.py`, `cli.py`, docs

## Acceptance
- [x] Mail of an important person is marked, unless it is an advert or suspicious
- [x] A pop-up holds no subject or message, and comes once for each new mail
- [x] No pop-up in the quiet hours, and none is lost
- [x] ruff, mypy, pytest green
- [ ] A pop-up seen on Om's PC
- [ ] Formal and friendly drafts tried with Bonsai

## Completion report
- **Changed:** the files listed above. No new packages, no new permissions.
- **Tested:** ruff, mypy and pytest on Linux with a stub model and made-up data, the pages in Chromium in both colors and at phone size, and the pop-up
  script, without its last step, on Windows in CI.
- **Reviewed:** code-reviewer. Fixed from the review: a forged sender could pass as an important person, a pop-up could come before the critic had seen the
  mail, every later message in a channel with an old mention raised a pop-up, and deleting records could break a run in progress.
- **Known limits:** a new tone counts for new drafts, not for one that is open. With "Today only", mail from the quiet hours before midnight is not told.
