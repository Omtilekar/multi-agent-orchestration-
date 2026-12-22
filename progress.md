# Progress

Current state only. Older entries move to [docs/history/](docs/history/).

**Milestone:** M0 (in progress)
**Last task:** 004 SQLite audit log and task board (done)
**Next task:** 005, next M0 items from ROADMAP.md (message types, fake Gmail fixtures, one agent end to end)

## State
- Repo scaffold, Claude Code setup (CLAUDE.md, rules, skills, subagents, hooks), CI and docs in place.
- `harness.llm.LocalLlm` is the model class for all agents: local Ollama only, one call at a time, one
  `ModelCallRecord` per call.
- `harness.storage` holds the SQLite database (`harness.db` in the data folder). Model calls are recorded
  by `AuditRepository`, tool calls by the ADK plugin `harness.core.audit.AuditPlugin`, and tasks by
  `harness.core.task_board.TaskBoard`. Nothing opens the real database yet: task 005 wires it up.
- Default local model: `ollama_chat/bonsai-2:9b` (ADR 0005), set through `HARNESS_MODEL`.
  Thinking is off unless `HARNESS_THINK=true`.
- No agents or connectors yet.
- `harness.env.load_env()` reads `.env`; the shell wins. Each entry point must call it first. Only the
  manual Ollama test does so far, because no command to start the harness exists yet.

## Known gaps
- Nothing deletes old audit rows or tasks yet, and task goals have no length limit. Both are needed before
  real email (M1). A crash leaves its tasks `running`.
- ADK logs the message of an exception raised in a tool, so connector tools must raise errors without
  content, as `ModelCallError` does (M1).
- Ollama cloud models are blocked by tag only; a local alias of one would pass.
- The protect_paths hook does not cover the PowerShell tool.

## Open decisions
- Slack in V1 (M1b) or after V1 (M8).
