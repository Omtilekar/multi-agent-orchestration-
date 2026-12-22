# Connectors

> Stub from task 001. Filled in from M1.

A **connector** owns auth and data access for one source and exposes **tools**: single, read-only,
typed capabilities (for example `search_emails`). Every tool returns a
Pydantic model. Agents receive tools through an explicit allow-list.

A mailbox implements `harness.connectors.gmail.Inbox`, which can only search. `EmailTools` turns it into the
agent's tool. Make a new one for each run. When a mailbox fails, only the class name of its exception reaches
the logs and the user, so raise a subclass of `InboxError` for each cause worth telling apart.

| Connector | Status | Tools | Scope |
| --- | --- | --- | --- |
| Gmail | made-up inbox (M0), real mail in M1 | `search_emails` | `gmail.readonly` |
| Slack | planned (M8) | channel and DM history | read scopes |
| Calendar | V2 | | read |
| GitHub | V2 | | read |

MCP: from M6, connectors are also served as local MCP servers and consumed with
`McpToolset(tool_filter=[...])`.
