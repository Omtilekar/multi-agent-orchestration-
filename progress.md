# Progress

Current state only. Older entries move to [docs/history/](docs/history/).

**Milestone:** M1 in progress
**Last task:** 006 delete old records, keep email text out of error messages (done)
**Next task:** 007, read-only Gmail connector

## State
- Repo scaffold, Claude Code setup (CLAUDE.md, rules, skills, subagents, hooks), CI and docs in place.
- `harness.llm.LocalLlm` is the model class for all agents: local Ollama only, one call at a time, one
  `ModelCallRecord` per call.
- `harness.storage` holds the SQLite database (`harness.db` in the data folder). Model calls are recorded
  by `AuditRepository`, tool calls by the ADK plugin `harness.core.audit.AuditPlugin`, and tasks by
  `harness.core.task_board.TaskBoard`.
- Default local model: `ollama_chat/bonsai-2:9b` (ADR 0005), set through `HARNESS_MODEL`.
  Thinking is off unless `HARNESS_THINK=true`.
- Rows older than `HARNESS_RETENTION_DAYS` (default 30) are deleted at each start (`harness.core.retention`).
- `uv run harness "<question>"` (`harness.cli`) runs the only agent so far, `harness.agents.email`, on the
  made-up inbox in `tests/fixtures/emails/`. Real Gmail has to implement `harness.connectors.gmail.Inbox`.
- `harness.env.load_env()` reads `.env`; the shell wins. Each entry point must call it first.

## Known gaps
- A crash leaves its tasks `running` until they are old enough to be deleted.
- `search_emails` blocks the event loop while it runs. Real Gmail needs it to be async (M1).
- A question takes about 13 s, of which only about 3 s is the model. The rest is not profiled yet.
- "What needs my attention?" also lists the newsletter, and the summary of a scam email can read like a to-do.
- Ollama cloud models are blocked by tag only; a local alias of one would pass.
- The protect_paths hook does not cover the PowerShell tool.

## Open decisions
- Slack in V1 (M1b) or after V1 (M8).
