# Connectors

> Stub from task 001. Filled in from M1.

A **connector** owns auth and data access for one source and exposes **tools**: single, read-only,
typed capabilities (for example `search_emails`). Every tool returns a
Pydantic model. Agents receive tools through an explicit allow-list.

A mailbox implements `harness.connectors.gmail.Inbox`, which can only search. `EmailTools` turns it into the
agent's tool. Make a new one for each run. When a mailbox fails, only the class name of its exception reaches
the logs and the user, so raise a subclass of `InboxError` for each cause worth telling apart.

## Gmail
Setup for the user: [gmail-setup.md](gmail-setup.md). Why there is no client library: ADR 0006.

- `google.py` is the only module that talks to Google. It allows three addresses, follows no redirects and retries
  when Gmail is busy. Google's error messages are dropped, because they can quote the request.
- `auth.py` signs in and out. `credentials.py` keeps the refresh token in Windows Credential Manager.
- `real.py` searches the inbox only, not spam, trash or archived mail. It reads the 50 newest matches and reports the IDs
  of the others (at most 450). If there are more than 50, mail that Gmail sorted as promotions comes last. Each of the model's words is quoted, so it cannot act as a Gmail operator. Gmail
  matches whole words, while the made-up inbox also matches parts of words.
- `message.py` works out who is behind an email: `advertising` if Gmail put it in promotions, `bulk` if it has an
  unsubscribe header or comes from a social site, `automated` if it comes from a no-reply address, else `person`. Mail from a
  discussion list counts as `person`. It prefers the plain text of an email, else turns its HTML into text without hidden parts. Attachments
  are never read. An email that cannot be read is skipped and counted as not read. Long links are cut to their site, to save context.

| Connector | Status | Tools | Scope |
| --- | --- | --- | --- |
| Gmail | real mail (M1), and a made-up inbox for tests and `--fake` | `search_emails` | `gmail.readonly` |
| Slack | planned (M8) | channel and DM history | read scopes |
| Calendar | V2 | | read |
| GitHub | V2 | | read |

MCP: from M6, connectors are also served as local MCP servers and consumed with
`McpToolset(tool_filter=[...])`.
