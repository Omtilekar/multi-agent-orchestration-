# Roadmap

Each milestone ends in something runnable, on fake data first. Full plan:
[project plan](https://claude.ai/artifact/MUHehUx3vs653iyosRoBat).

- [x] **M0. Runtime and fakes:** pinned ADK, Ollama wrapper with GPU lock, Pydantic message types,
      SQLite task board, audit log, fake Gmail fixtures, model benchmark.
      *Done when* a one-agent ADK app answers through Ollama on Windows, two parallel calls run one
      after the other, every call lands in the audit log, and the benchmark picks the model.
- [ ] **M1. Email agent and synthesizer:** read-only Gmail tool (`gmail.readonly`), Email agent,
      synthesizer, briefing graph. *Done when* `briefing run` produces a Markdown briefing from the real inbox.
- [x] **M2. Planner routing:** coordinator picks specialists per request.
      *Done when* the planner routes 30 eval questions correctly at least 90% of the time.
- [x] **M3. Critic loop:** schema checks, prompt-injection flags, bounded retry (max 2).
- [x] **M4. Chat and memory:** local chat, `nomic-embed-text` memory in SQLite.
- [x] **M5. Dashboard:** task board, runs, audit log, critic flags.
- [ ] **M6. MCP:** AI news (task 011, done early at Om's request). Gmail (and Slack) as local MCP servers through `McpToolset` with `tool_filter`.
- [ ] **M7. Packaging:** Tauri desktop app, Ollama check on start, scheduled morning briefing.
- [ ] **M8. Slack:** read-only Slack agent (task 018, done early at Om's request). Open: first run on the real workspace, Slack in the briefing.

**V2:** Calendar (the card on the home page came early, task 023; questions about the calendar are open), GitHub (the daily update came early, task 017; questions about GitHub are open).
