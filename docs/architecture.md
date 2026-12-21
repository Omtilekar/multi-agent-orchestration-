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

## Decisions
- [0001 Use Google ADK, pinned](decisions/0001-use-google-adk.md)
- [0002 Local-only data boundary](decisions/0002-local-only-data-boundary.md)
- [0003 SQLite behind a repository layer](decisions/0003-sqlite-repository-layer.md)
- [0004 uv for packaging](decisions/0004-uv-for-packaging.md)
