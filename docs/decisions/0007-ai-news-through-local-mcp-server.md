# 0007. AI news through a local MCP server

- Status: Proposed
- Date: 2026-12-25

## Context
Om asked for AI news over MCP: headlines first, and a summary only when wanted. The plan had news in V2 and MCP in M6.
News is the first untrusted text that comes from the open web, and the first feature that reaches sites other than
Google.

## Decision
- `harness.connectors.news.server` is a local MCP server over stdin and stdout, in its own process. It has two
  read-only tools: `list_headlines` and `read_article`.
- It reads RSS feeds of a fixed list of sites (`sources.py`) and can reach no other address. An article can only be read
  by the ID of a listed headline, so no caller can put text into a web request.
- Code calls the tools, not a model. The model gets one article and no tools, so an article cannot make it act.
- New dependency: the official `mcp` package, which ADK needs for `McpToolset` too, and `anyio`, which `mcp` is built on.

## Consequences
- Headlines need no model, so they show within seconds and without Ollama.
- The planner (M2) can give the same server to an agent through `McpToolset(tool_filter=[...])`.
- A site that changes its feed or blocks programs drops out. The command names the sites it could not read.
- The news sites see the computer's internet address and which article was opened, as with any browser.
