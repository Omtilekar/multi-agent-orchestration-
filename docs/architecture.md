# Architecture

> Stub from task 001. Filled in during M0-M1. Source of truth for the plan:
> [project plan](https://claude.ai/artifact/MUHehUx3vs653iyosRoBat).

## Overview
A modular monolith with plugin-ready interfaces. One planner routes each request to read-only
specialists; their typed results pass through a critic before a synthesizer writes the answer.
All agents share one GPU scheduler, one SQLite task board and one audit log.

## Data flow and the local boundary

```mermaid
flowchart LR
    subgraph Local machine
        GM[Gmail API<br/>gmail.readonly] --> EC[Email connector]
        EC --> SP[Specialist agents]
        PL[Planner] --> SP
        SP --> CR[Critic]
        CR --> SY[Synthesizer]
        SY --> BR[(Briefing + memory<br/>SQLite)]
        SP & CR & SY & PL --> LLM[GPU-locked LLM client]
        LLM --> OL[Ollama :11434]
        SP & CR & SY & PL --> AU[(Audit log)]
    end
    GM -. OAuth over HTTPS .- G((Google))
```

Only two kinds of calls leave the machine: requests for public news (`harness --news`), which hold nothing personal,
and the Gmail API call, to fetch your own mail. The Gmail call carries the model's search words, which can
quote an email, to Google, which already has that email. No model call leaves it.

## Modules
| Package | Owns |
| --- | --- |
| `harness.agents` | ADK planner, specialists, critic, synthesizer |
| `harness.connectors` | Auth + read-only tools per data source |
| `harness.llm` | LiteLlm wrapper, GPU lock, audit hook |
| `harness.core` | Task board, job queue, audit log, scheduler |
| `harness.memory` | Embedding memory service |
| `harness.storage` | Repositories over SQLite |
| `harness.schemas` | Pydantic messages and results |
| `harness.api` | FastAPI backend (M5+) |

## Settings
Settings are environment variables. Each harness entry point must call `harness.env.load_env()` once at startup,
which fills in what the shell has not set from `.env` in the project root. Only `HARNESS_*` and
`OLLAMA_API_BASE` are taken from the file, so it cannot turn on a proxy or a cloud key.
ADK's own `adk web` and `adk run` commands load the whole file instead, so do not use them. Importing
`harness` never reads the file, so unit tests do not depend on it.

## Model calls
Agents use `harness.llm.LocalLlm`, never `LiteLlm` directly.
- **Local only:** accepts `ollama_chat/<model>` names (no Ollama `:cloud` tags) and loopback URLs.
  Proxies, redirects, LiteLLM's price-list download, and LiteLLM globals or request options that could
  redirect or copy a prompt are switched off or refused. LiteLLM's Windows package has damaged
  tokenizer files that it would replace by downloading, so the harness repairs copies in the temp folder.
- **Thinking:** off unless `HARNESS_THINK=true`. The choice is sent with every call, because Ollama lets a
  thinking model think when it is missing.
- **Errors:** failures surface as `ModelCallError` with only the error type and status code. ADK logs
  exceptions with tracebacks, and provider messages can quote the prompt.
- **GPU lock:** one call at a time per process, first come first served, across threads and event loops.
  It is released before a complete response is handed to ADK, because ADK runs tools at that point and
  a tool may call a model. Partial stream chunks arrive while it is held.
- **Record:** each call emits one `ModelCallRecord` (run ID, model, status, timings, token counts; no
  text) to the recorder that `LocalLlm` requires. `run_context(run_id)` sets the run ID.

## Email agent
`harness.agents.email.run_email_agent` answers one question as one task: it searches with `search_emails`,
then returns an `EmailResult` (`answer`, `items`, `sources`, `confidence`). The mail comes from an `Inbox`: real Gmail
([connectors.md](connectors.md)) or the made-up one.

- **Code does the exact parts.** The tool says "yesterday" or "3 days ago" next to each email and numbers the
  emails. The model answers with numbers, and code fills in the IDs, senders and dates. Deadlines are
  quoted from the email, not worked out.
- **Text budget.** Ollama drops the start of a prompt that is too long, so the emails in one prompt together get
  only what `HARNESS_NUM_CTX` leaves free. Emails that do not fit are counted in `left_out`, and the task
  ends as `partial`. Matches that Gmail found but the connector did not read count too.
- **Checks.** The agent must search first, unless it declines to change something, and may only use emails it was shown. A bad answer gets up to
  two more tries. Each try is limited to 6 model calls.
- **Tools of any agent** are wrapped in `harness.agents.tools.ModelTool`, because ADK would send the model
  the `repr` of a Pydantic result, pass on arguments of the wrong type, and log the message of any exception.
  A failing tool surfaces as `harness.core.errors.ToolError`, which names only the tool and the exception
  class. The audit log records that class.
  `LocalLlm` writes nested tool types out in full, because Ollama drops JSON schema references.

## News agent
`harness --news` lists headlines without a model call. When the user picks one, `harness.agents.news.summarize_article`
makes a `NewsSummary` from that one article, as one task. Code calls the tools of the news MCP server
([connectors.md](connectors.md)); the agent itself has none, because the article is untrusted. An article that is longer
than the context is cut, and the summary says so.

## Database
One SQLite file, `harness.db` in `HARNESS_DATA_DIR` (default `data/`; a relative folder starts at the project
root). Each entry point opens `Database(database_path())` once and builds the repositories on it. Every
transaction uses its own connection, so threads and event loops can share them. Schema changes are
appended to `_MIGRATIONS` in `harness.storage.database` and run at the next start.

- **Audit log:** `AuditRepository` is the recorder for `LocalLlm`. Tool calls are written by
  `AuditPlugin(audit)`, which must be the first plugin of every ADK runner. Without it, tool calls are not
  recorded. Arguments are kept only for our own tools (`FunctionTool`), so an agent's final answer is
  recorded without its text. If a record cannot be written, the harness logs an error and the run goes on.
- **Task board:** `TaskBoard` tracks each agent's work in a run: queued, running, then done, partial,
  failed or cancelled. `start()` succeeds for only one caller.

- **Retention:** each entry point calls `harness.core.retention.delete_old_records` once at startup, before the
  run. It deletes model calls, tool calls and tasks older than `HARNESS_RETENTION_DAYS` (default 30, at
  least 1), including tasks a crash left `running`. It then rebuilds the file with `VACUUM`,
  because SQLite leaves the text of deleted rows in it, and its `secure_delete` option misses some copies.
  A new table that holds personal data must be added there.

## Decisions
- [0001 Use Google ADK, pinned](decisions/0001-use-google-adk.md)
- [0002 Local-only data boundary](decisions/0002-local-only-data-boundary.md)
- [0003 SQLite behind a repository layer](decisions/0003-sqlite-repository-layer.md)
- [0004 uv for packaging](decisions/0004-uv-for-packaging.md)
- [0005 bonsai-2:9b as the default local model](decisions/0005-bonsai-default-local-model.md)
- [0006 Gmail without a client library](decisions/0006-gmail-without-client-library.md)
- [0007 AI news through a local MCP server](decisions/0007-ai-news-through-local-mcp-server.md)
