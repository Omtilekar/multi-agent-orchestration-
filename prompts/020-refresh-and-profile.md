# 020: Refresh, hourly updates and the Profile page

Status: in progress
Branch: claude/project-thread-ct02ul
Milestone: asked for by Om, outside the roadmap

## Goal
The home page updates itself every hour, each tab can be refreshed, and a Profile page holds the settings and connects the accounts.

## Scope
- In: refresh per tab and for all, automatic updates, `HomeSettings`, connecting and disconnecting Gmail, Slack and GitHub on the page.
- Out, in a second part: important people, notifications, dark mode, reply tone, order of the cards, deleting saved data.
- Out, in other threads: Google Calendar, desktop icon, start with Windows, installer.

## Files
- New: `api/home/profile.py`, `api/home/accounts.py`, `schemas/settings.py`, `storage/settings.py`, ADR 0016, tests
- Changed: `api/home/{desk,app,pages}.py`, `api/dashboard/server.py` (forms with a file), sign-in modules of Gmail and Slack, `cli.py`, docs

## Acceptance
- [x] Refreshing one tab stays on it and gets only that part
- [x] It updates without an open page, and tries a part that failed again after 5 minutes
- [x] Disconnecting takes the content of the account off the page
- [x] No secret is logged, stored in the database or shown
- [x] ruff, mypy, pytest green
- [ ] Each account connected on Om's PC

## Completion report
