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

Only the Gmail API call leaves the machine, to fetch your own mail. No model call leaves it.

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

## Database
One SQLite file, `harness.db` in `HARNESS_DATA_DIR` (default `data/`; a relative folder starts at the project
root). Each entry point opens `Database(database_path())` once and builds the repositories on it. Every
transaction uses its own connection, so threads and event loops can share them. Schema changes are
appended to `_MIGRATIONS` in `harness.storage.database` and run at the next start.

- **Audit log:** `AuditRepository` is the recorder for `LocalLlm`. Tool calls are written by
  `AuditPlugin(audit)`, which must be the first plugin of every ADK runner. Without it, tool calls are not
  recorded. If a record cannot be written, the harness logs an error and the run goes on.
- **Task board:** `TaskBoard` tracks each agent's work in a run: queued, running, then done, partial,
  failed or cancelled. `start()` succeeds for only one caller.

## Decisions
- [0001 Use Google ADK, pinned](decisions/0001-use-google-adk.md)
- [0002 Local-only data boundary](decisions/0002-local-only-data-boundary.md)
- [0003 SQLite behind a repository layer](decisions/0003-sqlite-repository-layer.md)
- [0004 uv for packaging](decisions/0004-uv-for-packaging.md)
- [0005 bonsai-2:9b as the default local model](decisions/0005-bonsai-default-local-model.md)
