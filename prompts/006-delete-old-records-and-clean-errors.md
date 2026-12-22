# 006: Delete old records and keep email text out of errors

Status: done
Branch: claude/project-thread-35258t
Milestone: M1

## Goal
Two gaps are closed before real Gmail is connected: old rows in `harness.db` are deleted automatically, and
the text of an email cannot reach the logs through an error message.

## Scope
- In:
  - Model calls, tool calls and tasks older than `HARNESS_RETENTION_DAYS` are deleted at each start.
    The default is 30 days, the limit `.claude/rules/security.md` already sets for summaries. The
    dashboard (M5) needs 7.
  - The database file is rebuilt after that, so the deleted text is gone from it.
  - Any exception of a tool is replaced by one that names only the tool and the exception class.
- Out:
  - Real Gmail and OAuth (task 007).
  - Deleting while the harness is not running (scheduler, M7), and encrypting the database.
  - New dependencies.

## Files
- New: `src/harness/core/{errors,retention}.py`, `tests/unit/test_retention.py`
- Changed: `src/harness/agents/tools.py`, `src/harness/cli.py`, `src/harness/connectors/gmail/inbox.py`,
  `src/harness/core/audit.py`, `src/harness/llm/client.py`, `src/harness/storage/{audit,database,tasks}.py`,
  `tests/e2e/test_email_agent.py`, `tests/unit/test_{audit,cli}.py`, `.env.example`, docs

## Acceptance
- [x] Rows older than the limit are gone after a start, newer ones stay
- [x] Deleted text is no longer in any file of the data folder
- [x] A wrong setting stops the start with an explanation
- [x] A failing tool leaves no text of its error in the logs, the database or the error that reaches the user
- [x] A made-up tool name is neither logged nor stored
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** the files listed above.
- **Tested:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run pytest`
  (234 passed, Linux; CI also runs Windows). The tests for deleted text and for made-up tool names fail
  when their fix is taken out. A throwaway script found no deleted text in 40 databases with random contents.
- **Reviewed:** code-reviewer (no findings) and security-auditor. Fixed from the audit: SQLite's
  `secure_delete` left some deleted text readable, so the file is now rebuilt with `VACUUM`; a tool name
  that the model made up was stored in the audit log.
- **Deferred:**
  - Search arguments are stored as the model wrote them, also when the tool refuses them, so they can
    quote an email for up to 30 days.
  - Nothing is deleted while the harness is not started. The scheduler (M7) can call the same function.
  - `VACUUM` rewrites the whole file at each start. Fine at today's size; check again when memory (M4)
    makes the database bigger.
  - Not run on Windows with real Ollama. The model calls did not change.
