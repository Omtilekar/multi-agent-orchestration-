# 002: GPU-locked Ollama model client

Status: done
Branch: task/002-gpu-locked-ollama-client
Milestone: M0

## Goal
`harness.llm` provides the one model class every agent will use: a wrapper around ADK's `LiteLlm`
that only talks to Ollama on this machine, runs one model call at a time, and emits a metadata-only
record for each call. A one-agent ADK app can answer through it, and two parallel calls run one after
the other. This covers the first two parts of M0's "done when"; the audit table and model choice follow.

## Scope
- In:
  - Model wrapper that accepts only `ollama_chat/<model>` names and a loopback base URL.
  - Process-wide GPU lock shared by all wrapper instances.
  - `ModelCallRecord` schema (run ID, model, status, queue wait, duration, token counts) and a small
    recorder interface, with a default that writes the record to the standard logger.
  - Settings from environment variables: model name, base URL, timeout, context length.
  - Fakes-only unit tests, plus one manual `-m ollama` test.
- Out:
  - SQLite audit log and task board (next M0 tasks; the audit log will implement the recorder).
  - Picking the model (`bench/bench.py`), fake Gmail fixtures, any real agent or connector.
  - Locking across separate processes: V1 is one process.
  - New dependencies.

## Files
- New: `src/harness/llm/client.py`, `src/harness/llm/gpu_lock.py`, `src/harness/llm/settings.py`,
  `src/harness/schemas/model_call.py`
- New tests: `tests/unit/test_llm_client.py`, `tests/unit/test_gpu_lock.py`,
  `tests/unit/test_llm_settings.py`, `tests/integration/test_ollama_agent.py`
- Changed: `src/harness/llm/__init__.py`, `src/harness/schemas/__init__.py`, `docs/architecture.md`
- `.env.example`: Claude is denied access to `.env.*`, so Om adds the new variable names by hand.

## Plan
1. Add `ModelCallRecord` and the settings, with validation tests. There is no default model: a missing
   model name is a clear error until the benchmark picks one.
2. Add the GPU lock, with tests for ordering and for release on error and cancellation.
3. Add the wrapper, test first. Points found in the pinned ADK 2.17.1 source:
   - ADK runs tools while the model's response generator is still open. The lock must be released
     *before* the final response is yielded, or an agent used as a tool would deadlock.
   - `LlmRequest.model` overrides the wrapper's own model, so it needs the same `ollama_chat/` check.
   - `LiteLlm` logs whole requests at DEBUG, so that logger is held at INFO or above.
4. Test a one-agent ADK app end to end on a fake LiteLLM client.
5. Add the manual Ollama test and update the architecture doc.

## Acceptance
- [x] Two parallel calls through two wrapper instances never overlap (fake client records timings)
- [x] The lock is released on success, error, cancellation, and when a caller stops reading a stream early
- [x] A tool that makes its own model call completes without deadlock
- [x] `ollama/...`, cloud model names and non-loopback URLs are rejected, including via `LlmRequest.model`
- [x] Every call, including failures, emits exactly one `ModelCallRecord`
- [x] Fixture prompt and response strings never appear in captured logs, even at DEBUG
- [x] One-agent ADK app answers on the fake client
- [x] `uv run pytest -m ollama` answers on Om's machine (manual, needs an installed model)
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** the files listed above, plus `tests/unit/test_llm_wire.py` (real HTTP stack against stub
  servers) and `tests/conftest.py` (LiteLLM import settings). Separate commit: `.env.example` is now
  readable by Claude.
- **Tested:** `uv run ruff check .`, `uv run mypy`, `uv run pytest` (90 passed), and
  `uv run pytest -m ollama` with `qwen3.5:9b` (1 passed: two parallel agents, one after the other).
- **Reviewed:** code-reviewer and security-auditor, no Critical findings. All "Should fix" items fixed:
  lock kept by a waiter on a closed event loop, recorder failures, provider error text in ADK logs,
  `extra_body` model override, proxies, redirects, LiteLLM aliases and callbacks.
- **Deferred:**
  - Cloud models are detected by tag only. A local alias of an Ollama cloud model would pass.
  - ADK's `run_debug()` logs user text at INFO, so do not use it with real data.
  - The protect_paths hook does not cover the PowerShell tool (existing gap from task 001).
  - `HARNESS_MODEL_TIMEOUT_S` and `HARNESS_NUM_CTX` are not in `.env.example` yet (Om). Nothing loads
    `.env` yet, so variables must be set in the shell.
