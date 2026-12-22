---
name: new-agent
description: Scaffold a new read-only ADK specialist agent with its Pydantic result schema, tool allow-list, fake fixtures and tests. Use when adding a specialist (email, slack, calendar, github) to the harness.
argument-hint: "[agent-name] [data source]"
paths: ["src/harness/agents/**", "src/harness/connectors/**"]
---

New specialist: $ARGUMENTS

Follow `.claude/rules/adk.md` and `.claude/rules/security.md`.

1. Schema: add `<Name>Result` to `src/harness/schemas/` with `items`, `sources`, `confidence`.
2. Connector (if new): `src/harness/connectors/<source>/` with auth (credentials from `secrets/`
   via config, never hard-coded) and **read-only** tools only. Each tool returns a Pydantic model.
3. Agent: `src/harness/agents/<name>.py`. Model from `harness.llm` (GPU-locked wrapper), tools from
   an explicit allow-list wrapped in `ModelTool`, instruction that labels source text as untrusted data.
4. Fixtures: `tests/fixtures/<source>/` with fake data including at least one prompt-injection case.
5. Tests: unit tests for tools with fakes; one e2e test through the agent with a recorded model reply.
6. Register it with the planner and add routing examples to `evals/`.
7. Update `docs/connectors.md` (tools, scopes, permission tier) and run all checks.
