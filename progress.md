# Progress

Current state only. Older entries move to [docs/history/](docs/history/).

**Milestone:** M0 (in progress)
**Last task:** 002 GPU-locked Ollama model client (done)
**Next task:** 003, next M0 item from ROADMAP.md (SQLite audit log and task board)

## State
- Repo scaffold, Claude Code setup (CLAUDE.md, rules, skills, subagents, hooks), CI and docs in place.
- `harness.llm.LocalLlm` is the model class for all agents: local Ollama only, one call at a time, one
  `ModelCallRecord` per call. Records go to the log until the SQLite audit log exists.
- Default local model: `ollama_chat/bonsai-2:9b` (ADR 0005), set through `HARNESS_MODEL`.
- No agents, connectors or storage yet. Nothing loads `.env` yet: set `HARNESS_MODEL` in the shell.

## Known gaps
- Ollama cloud models are blocked by tag only; a local alias of one would pass.
- The protect_paths hook does not cover the PowerShell tool.
- `LocalLlm` does not turn thinking off, so `bonsai-2:9b` thinks on every call (ADR 0005).

## Open decisions
- Slack in V1 (M1b) or after V1 (M8).
- GitHub remote not created yet.
