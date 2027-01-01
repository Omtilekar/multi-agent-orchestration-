# 040: Actions with approval

Status: done
Branch: claude/project-thread-i20ga9 (built on task 039)
Milestone: asked for by Om, outside the roadmap

## Goal
The app prepares a step and does it only after a yes of the user. Om chose email replies only, with the permission `gmail.send`.

## Scope
- In: an approval step for any action, sending a reply from the home page, a sign-in of its own for sending.
- Out: Slack messages, archiving or marking mail in Gmail, reply to all, attachments, sending from the terminal, "always allow".

## Acceptance
- [x] The page shows address, subject and text of exactly what is sent, and nothing is sent before the yes
- [x] A yes works once, and not for an older version or another mail, tested
- [x] No agent can send, tested
- [x] The sign-in for reading stays `gmail.readonly`
- [x] No address or text of a reply in logs and records of calls, tested
- [x] ruff, mypy, pytest green
- [ ] Tried with a real account (only Om can)

## Completion report
- **Result:** replies can be sent from the home page after two clicks.
- **Changed:** `core/approval.py`, package `connectors/outbox`, `api/home/approve_page.py`, `Desk.send_reply`, a Sending replies account on the Profile page, ADR 0029, `docs/sending-setup.md`. No new dependency.
  The sign-ins of the calendar and of sending share `log_in_apart` and `log_out_apart`.
- **Tested:** unit and e2e tests with a made-up Google on Linux. No real mail was sent.
- **Open:** a real sign-in and a real reply, and whether Gmail refuses a conversation of another account, as expected.
