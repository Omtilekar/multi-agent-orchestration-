# 0029. A reply is sent after a yes to exactly that reply

- Status: Accepted
- Date: 2026-12-26

## Context
Om wants the app to act, with approval: an agent prepares a step, and it is done only after a click (task 040). Of three choices, Om picked email replies only. Posting in Slack would have given
the one Slack sign-in the right to write, and tidying up Gmail needs `gmail.modify`, which covers reading, sending and moving all mail to the trash. Text in a mail is untrusted, and
small models make mistakes, so neither may decide that something is sent, or to whom.

## Decision
- **The yes is for one exact action.** `harness.core.approval` holds what waits. The action cannot change, the page shows that object and not the draft, and the yes carries its random ID. It works once.
- **No agent can send.** `connectors/outbox` is no tool. The reply agent only writes a draft, as before.
- **Code decides who gets it:** the one address in the Reply-To or From header, nobody in copy. The page points out when it is not the address of the sender.
- **A sign-in of its own with `gmail.send`,** as with the calendar (ADR 0019). The one that reads stays read-only, and the one that sends cannot read.
- **Never twice.** A reply is not tried again by itself. If the connection breaks after it went out, the page says that nobody can know.
- **The records hold the ID of the answered mail and the time,** not the address or the text. If learning is on, the text is kept like that of a copied reply (ADR 0022).

## Consequences
- Somebody who steals this sign-in could send mail as the user. It is missing until the user connects it.
- Two clicks for each reply. There is no "always allow".
- Another action, such as a Slack message, can use the same approval, but needs its own decision by Om.
- `gmail.send` cannot tell which account it belongs to. Google's page suggests the right one, and the reply names a conversation of the mailbox that was read.
