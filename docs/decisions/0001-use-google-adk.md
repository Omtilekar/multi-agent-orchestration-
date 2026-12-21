# 0001. Use Google ADK, pinned to an exact version

- Status: Accepted
- Date: 2026-12-21

## Context
We need agent wiring (fixed graphs for the briefing, LLM routing for chat), local models via Ollama,
and MCP support. Building orchestration from scratch was the alternative.

## Decision
Use Google ADK (Python 2.x) for agents, workflows and MCP tools, with models through
`LiteLlm("ollama_chat/<model>")`. Pin an exact version (`google-adk==2.17.1` at scaffold time).
Keep the task board, audit log, critic checks, GPU lock and memory in our own code and tables.

## Consequences
- Less orchestration code to write; ADK's graph and MCP features come for free.
- ADK ships breaking changes inside 2.x, so upgrades are deliberate: a new ADR or note, and a green
  eval run first.
- Our records survive framework storage changes.
