---
paths: ["src/harness/agents/**", "src/harness/llm/**", "src/harness/connectors/**"]
---
# Google ADK conventions

- Models: `LiteLlm(model="ollama_chat/<model>")` via the wrapper in `harness.llm`, which takes the GPU
  lock and writes the audit record. Never construct `LiteLlm` directly in an agent.
- Fixed flows (daily briefing) are graph `Workflow`s with explicit edges. Flexible routing (chat) uses
  the planner/coordinator agent. Don't mix the two in one agent.
- Specialists own one data source, get only read tools, and return a Pydantic result
  (`items`, `sources`, `confidence`).
- MCP tools: `McpToolset(..., tool_filter=[...])` with an explicit allow-list of read tools.
- Every loop has a max iteration count; the critic retries at most 2 times, then ships with a warning.
- Keep our task board, audit log and memory in our own tables, not ADK session storage.
- Check the pinned ADK version's docs before using an API; ADK changes inside 2.x.
