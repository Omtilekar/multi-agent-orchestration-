# Progress

Current state only. Older entries move to [docs/history/](docs/history/).

**Milestone:** M0 (in progress)
**Last task:** 003 load `.env` at startup (done)
**Next task:** 004, next M0 item from ROADMAP.md (SQLite audit log and task board)

## State
- Repo scaffold, Claude Code setup (CLAUDE.md, rules, skills, subagents, hooks), CI and docs in place.
- `harness.llm.LocalLlm` is the model class for all agents: local Ollama only, one call at a time, one
  `ModelCallRecord` per call. Records go to the log until the SQLite audit log exists.
- Default local model: `ollama_chat/bonsai-2:9b` (ADR 0005), set through `HARNESS_MODEL`.
  Thinking is off unless `HARNESS_THINK=true`.
- No agents, connectors or storage yet.
- `harness.env.load_env()` reads `.env`; the shell wins. Each entry point must call it first. Only the
  manual Ollama test does so far, because no command to start the harness exists yet.

## Known gaps
- Ollama cloud models are blocked by tag only; a local alias of one would pass.
- The protect_paths hook does not cover the PowerShell tool.

## Open decisions
- Slack in V1 (M1b) or after V1 (M8).
