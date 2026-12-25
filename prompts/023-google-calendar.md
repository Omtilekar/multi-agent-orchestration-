# 023: Google Calendar and meetings from mail

Status: done
Branch: claude/project-thread-30p6mz
Milestone: asked for by Om, outside the roadmap

## Goal
The fifth card of the home page shows Google Calendar. If somebody suggests a meeting in a mail, the page offers to add it with a reminder 10 minutes before.

## Scope
- In: `harness.connectors.calendar`, `--login calendar`, the card, its page, connecting it in Profile, times in mails, the form to add a meeting.
- Out: changing or deleting events, guests, other calendars than the main one, questions about the calendar in the chat, pop-ups of the harness itself.

## Acceptance
- [x] Nothing is added without a click, and nothing twice
- [x] No request can change or delete an event
- [x] No text of an event or a mail is in the database or the logs
- [x] ruff, mypy, pytest green
- [x] The meetings agent tried with Bonsai and made-up mail on Om's PC
- [ ] Tried with a real calendar

## Completion report
- **Changed:** `connectors/calendar/`, `core/times.py`, `agents/meetings.py`, `schemas/calendar.py`, `api/home/`, `cli.py`, and the sign-in flow in
  `connectors/gmail/auth.py`, which now takes the permission as a parameter. No new packages. One new permission, chosen by Om (ADR 0019).
- **Tested:** ruff, mypy and pytest on Linux, over HTTP with a stub model and made-up data, by hand in Chromium, and the meetings agent with Bonsai: 16 of 16.
- **Reviews:** code and security. Fixed: an account from before was still used for up to an hour after connecting another one; Gmail and the calendar ended each
  other's access at Google; time zones such as "GMT-05:00"; a meeting deleted in the calendar could not be added again.
- **Deferred:** a run with a real calendar.
