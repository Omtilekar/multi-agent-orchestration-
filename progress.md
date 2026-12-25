# Progress

Current state only. Older entries move to [docs/history/](docs/history/).

**Milestone:** M1 in progress
**Last task:** 007 read-only Gmail (code done, first run on the real inbox open)
**Next task:** 008, synthesizer and briefing graph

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
  user's Gmail inbox. `--fake` uses the made-up inbox in `tests/fixtures/emails/`.
- `harness --login` signs in to one Gmail account, read-only (`docs/gmail-setup.md`, ADR 0006).
- `harness.env.load_env()` reads `.env`; the shell wins. Each entry point must call it first.

## Known gaps
- A crash leaves its tasks `running` until they are old enough to be deleted.
- On real Gmail the sign-in works, but no question has been answered yet. `harness --check` tests the connection
  without showing mail.
- White or tiny text in an HTML email still reaches the model.
- A question takes about 13 s, of which only about 3 s is the model. The rest is not profiled yet.
- "What needs my attention?" also lists the newsletter, and the summary of a scam email can read like a to-do.
- Ollama cloud models are blocked by tag only; a local alias of one would pass.
- The protect_paths hook does not cover the PowerShell tool.

## Open decisions
- Slack in V1 (M1b) or after V1 (M8).
