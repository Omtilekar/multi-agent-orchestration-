# Connectors

> Stub from task 001. Filled in from M1.

A **connector** owns auth and data access for one source and exposes **tools**: single, read-only,
typed capabilities (for example `get_recent_threads`, `search_emails`). Every tool returns a
Pydantic model. Agents receive tools through an explicit allow-list.

| Connector | Status | Tools | Scope |
| --- | --- | --- | --- |
| Gmail | planned (M1) | `get_recent_threads`, `search_emails`, `get_thread` | `gmail.readonly` |
| Slack | planned (M8) | channel and DM history | read scopes |
| Calendar | V2 | | read |
| GitHub | V2 | | read |

MCP: from M6, connectors are also served as local MCP servers and consumed with
`McpToolset(tool_filter=[...])`.
