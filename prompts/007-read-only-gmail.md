# 007: Read-only Gmail

Status: done
Branch: claude/project-thread-fjdwr4
Milestone: M1

## Goal
`uv run harness "<question>"` answers from Om's real Gmail inbox. The harness can only read it, and the sign-in is
kept in Windows Credential Manager.

## Scope
- In:
  - `harness --login` and `--logout`, with the `gmail.readonly` scope only.
  - `GmailInbox`, which implements `Inbox`: search, readable text from plain and HTML mail, clear errors.
  - `search_emails` no longer blocks the event loop.
  - `--fake` for the made-up inbox. Real Gmail is the default.
- Out:
  - More than one account, attachments, and mail outside the inbox.
  - Synthesizer and briefing graph (rest of M1).
  - New dependencies (ADR 0006).

## Files
- New: `src/harness/connectors/gmail/{auth,credentials,google,message,real}.py`, `docs/gmail-setup.md`, ADR 0006,
  `tests/unit/test_gmail_{auth,inbox}.py`, `tests/integration/test_gmail.py`
- Changed: `src/harness/connectors/gmail/{__init__,fake,inbox,tools}.py`, `src/harness/agents/tools.py`,
  `src/harness/cli.py`, `src/harness/schemas/`, tests, docs

## Acceptance
- [x] The sign-in asks for `gmail.readonly` only, and any other grant is refused
- [x] Only GET requests go to Gmail, only to fixed Google addresses
- [x] The model's search words cannot act as Gmail operators
- [x] Matches that were not read are counted in `left_out`
- [x] Errors tell the user what to do and quote neither email text nor tokens
- [x] ruff, mypy, pytest green
- [x] An answer from the real inbox on Om's PC

## Completion report
- **Changed:** the files listed above.
- **Tested:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` (also for Windows) and
  `uv run pytest` (296 passed, 1 skipped on Linux). The skipped test covers Credential Manager and runs in the Windows CI job.
- **Reviewed:** code-reviewer and security-auditor. Fixed from the reviews: a crafted subject could break every
  search, old records were not deleted without a sign-in, visible text with a `backface-visibility` style was dropped,
  and `--logout` could claim success after a refusal.
- **First run on the real inbox:** signing in worked, the first question failed with "an answer that the harness does not
  understand". The likely cause, not confirmed, is an empty answer when nothing matches. That is now read as no matches,
  and `harness --check` names any other cause without showing mail.
- **Second run:** answered from the real inbox with Bonsai. Marketing mail was marked `urgent` or `reply`, which is left
  for a later task.
- **Deferred:** more accounts, attachments, and mail outside the inbox. `.claude/rules/security.md` still says that
  credentials live only in `secrets/` and `.env`; Om has to decide on that rule.
