# 004: SQLite audit log and task board

Status: done
Branch: claude/project-thread-yikxb0
Milestone: M0

## Goal
Every model call and every tool call leaves one row in a local SQLite database, and the work of a run can
be tracked as tasks that survive a restart. Task 005 builds the first agent on top of both.

## Scope
- In:
  - `harness.storage`: the database file (`HARNESS_DATA_DIR/harness.db`), numbered schema upgrades,
    and repositories for audit records and tasks.
  - Audit log for model calls: `AuditRepository` plugs into `LocalLlm`. The recorder becomes a required
    argument, so no agent can be built whose calls go unrecorded, and `LogRecorder` is removed.
  - Audit log for tool calls: `AuditPlugin`, an ADK plugin for the runner. It covers every agent and
    tool in the app, including failed and cancelled calls and tool names the model made up.
  - Task board: `TaskBoard` with queued, running, done, partial, failed and cancelled.
- Out:
  - Job queue and scheduler, and recovering tasks left `running` by a crash.
  - Deleting old audit rows and tasks. Nothing real is stored before M1.
  - Any screen or command that shows the records (M5).
  - New dependencies. `sqlite3` ships with Python.

## Privacy
- Tool results are stored as a SHA-256 hash, never as text, because they will hold email bodies.
- Tool arguments are stored, cut to 500 characters: an audit needs to show what was asked for.
- Task goals are stored in full. They can quote what Om asked.
- All of it stays in the gitignored data folder. None of it goes to the text logs.

## Files
- New: `src/harness/storage/{database,audit,tasks}.py`, `src/harness/core/{audit,task_board}.py`,
  `src/harness/schemas/{tool_call,task}.py`, and unit tests for them
- Changed: `src/harness/llm/{client,__init__}.py`, `src/harness/schemas/{model_call,__init__}.py`,
  the LLM tests, `tests/integration/test_ollama_agent.py`, `.gitignore`, docs, `progress.md`,
  `CHANGELOG.md`

## Plan
1. Database file and upgrades, then the two repositories.
2. The tool-call plugin and the task board on top of them.
3. Make the model client's recorder required and use the audit log in the manual Ollama test.

## Acceptance
- [x] An agent run with a tool leaves its model calls and its tool call in the database under one run ID
- [x] Failed, cancelled and unknown-tool calls are recorded too
- [x] Tool results never appear in the database file, nor in the logs of a successful call
- [x] A broken audit log does not lose the answer
- [x] Records and tasks survive reopening; two threads can write at once
- [x] A task cannot skip a step or finish twice
- [x] ruff, mypy, pytest green
- [ ] `uv run pytest -m ollama` writes both calls to a database on Om's machine (manual)

## Completion report
- **Changed:** the files listed above.
- **Tested:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`, and `uv run pytest`
  (175 passed, Linux; CI also runs Windows).
- **Reviewed:** code-reviewer and security-auditor, no Critical findings. Fixed: a made-up tool name was
  stored at full length, `{"error": ...}` results counted as successes, and a result that could not be
  hashed lost its record.
- **Deferred:**
  - Before real email (M1): deleting old rows, a length limit on task goals, and tools that raise errors
    without content, because ADK logs exception messages.
  - Nothing opens the real `harness.db` yet. Task 005 wires it into the first agent.
  - The manual Ollama check needs Om's machine.
