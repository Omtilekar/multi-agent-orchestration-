---
paths: ["src/**/*.py"]
---
# Python conventions

- Python 3.12, `from __future__ import annotations`, full type hints; `mypy --strict` must pass.
- Data crossing a boundary (tool result, agent message, model output, DB row) is a Pydantic v2 model
  in `harness.schemas`. No bare dicts between modules.
- All SQLite access goes through repositories in `harness.storage`. No SQL elsewhere.
- Paths via `pathlib.Path`; config via environment (`.env` loaded once at startup), never hard-coded.
- Errors: raise specific exceptions; a failing connector marks the job `partial`, it does not crash the run.
- Logging: `logging.getLogger(__name__)`, structured fields, every line carries the run ID.
- Async for I/O (connectors, Ollama); model calls still serialize through the GPU lock.
