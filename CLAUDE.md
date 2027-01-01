# Project: local-harness

A local multi-agent harness for Windows. A planner agent splits a request across read-only
specialist agents (Email first, then Slack, Calendar, GitHub), a critic checks their typed results,
and a synthesizer writes the daily briefing or chat answer. Python 3.12 + uv, Google ADK (pinned),
Ollama on one 8 GB GPU, SQLite. **Personal data never leaves the machine** (see @docs/security.md).

## Commands
- Install / update env: `uv sync`
- All unit + e2e tests (fakes only): `uv run pytest`
- Ask the agents (needs Ollama): `uv run harness --fake "What needs my attention?"` (made-up mail, Slack and news),
  or `uv run harness --fake --briefing`. Without
  `--fake` it reads Om's real Gmail and Slack: never run that yourself, the output is personal data.
- Chat with memory: `uv run harness --fake --chat`. Never without `--fake`
- Draft an email reply: `uv run harness --fake --reply sofia`. Never without `--fake`
- AI news (public sites, needs Ollama for summaries): `uv run harness --news`, or with `--fake`
- GitHub update: `uv run harness --fake --github` (or `--github-page`). Never without `--fake`: it shows Om's private
  repositories. Never run `--github-daily`: it changes the Windows Task Scheduler of the PC
- Dashboard with made-up runs, to show or test: `uv run harness --dashboard --fake`. It replaces what is in `demo.db`. Without `--fake` it
  shows Om's real data: never run or open that yourself
- Home page (mail, news, GitHub, Slack and calendar as cards, needs Ollama): `uv run harness --home --fake`. Never without `--fake`: it shows Om's
  real mail, messages and calendar. Never add an event to a real calendar or send a real mail yourself
- Search mail, Slack and notes by meaning: `uv run harness --fake --search "Who needs my signature?"`. Never without `--fake`
- Ask by voice (Windows, needs Ollama and the speech models): `uv run harness --fake --voice`. Never without `--fake`, and never open Om's microphone without asking
- What the desktop icon starts: `uv run python -m harness.start --fake`. Never without `--fake`. Never run `packaging/windows/try-setup.ps1` or the
  setup file on Om's PC
- One test: `uv run pytest tests/unit/test_x.py::test_name -q`
- Real Gmail (manual only, never CI): `uv run pytest -m integration`
- Real Ollama (manual only): `uv run pytest -m ollama`
- Lint + format: `uv run ruff check --fix . ; uv run ruff format .`
- Types: `uv run mypy`
- All checks as in CI: `uv run pre-commit run --all-files`
- Planner routing eval (made-up questions, needs Ollama): `uv run python evals/routing.py`
- Chat eval (made-up, needs Ollama and `nomic-embed-text`): `uv run python evals/chat.py`
- Memory eval (made-up, needs Ollama): `uv run python evals/memory.py`
- Attacks eval (made-up, needs Ollama): `uv run python evals/attacks.py`
- Feedback eval (made-up, needs Ollama): `uv run python evals/feedback.py`
- Search eval (made-up, needs Ollama and `nomic-embed-text`): `uv run python evals/search.py`
- Voice eval (made-up, needs Ollama, downloads 810 MB, no microphone): `uv run python evals/voice.py`
- Small model eval (made-up, needs Ollama, unloads its models): `uv run python evals/model_choice.py --small ollama_chat/<model>`
- Model benchmark: `uv run python bench/bench.py --models <a> <b>`

## Workflow
- Work comes as numbered tasks: `/start-task` opens `prompts/NNN-slug.md` and branch `task/NNN-slug`;
  `/finish-task` runs checks, writes the completion report, updates progress.md, commits.
- One task = one branch = one PR into `main`. Never commit to `main` directly.
- Plan first (`/plan-feature`) for anything touching more than 2 files.
- Bug fix: write the failing test first.
- Conventional Commits: `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`.
- Done means: ruff, mypy and pytest pass, progress.md updated, completion report written.
- Record lasting design choices as an ADR with `/new-adr`.

## Ask Om before
- Adding any dependency not already in pyproject.toml.
- Moving or renaming modules, or any refactor across more than one package.
- Anything that sends, deletes, labels or posts (agents only read. The user can add a meeting with a click, ADR 0019,
  and send a reply with a yes to exactly what the page shows, ADR 0029).
- Requesting a new OAuth scope or adding a cloud model call.

## Conventions
- `src/harness/`: `agents/` ADK agents, `connectors/` auth + read-only tools, `llm/` model client + GPU
  lock, `core/` task board / job queue / audit / scheduler, `memory/`, `storage/` (all SQLite access),
  `schemas/` Pydantic messages, `api/` dashboard.
- Every tool returns a Pydantic model. Every model output is validated against a schema.
- An agent gets a tool only if `harness.core.rights` lists it, and what a model wrote for the user goes through `Run.cleaned` (ADR 0024).
- A new kind of work in a run is a step in `harness.core.tracing` (ADR 0026): only our own names, times and counts in it, never text. Never make its provider global.
- An action outside the PC goes through `harness.core.approval`: the page shows all of it, and one yes of the user does exactly that, once. No agent imports `connectors/outbox`.
- Core never imports UI or API code. Scheduler only enqueues jobs; no business logic in it.
- Only `harness.agents.outside` may ask the AI of another company, and only about a public `Article` (ADR 0021). Never give it another input.

## Gotchas
- LiteLlm model strings must be `ollama_chat/<model>`, not `ollama/` (that loops on tool calls).
- Wrap agent tools in `harness.agents.tools.ModelTool`; ADK sends the model a `repr` of Pydantic results.
- Every model call goes through the GPU lock in `harness.llm`; one 8 GB GPU cannot run two 8B models.
- A small model (`HARNESS_SMALL_MODEL`, off) only gets agents in `harness.llm.model_choice.EASY`: no tools, and they only pick (ADR 0027).
- ADK is pinned to an exact version on purpose; upgrades need an ADR and a green eval run.
- Windows: use `pathlib`, never hard-coded `/` or `\`; MCP stdio servers need the Proactor event loop.
- Claude cannot read `secrets/`, `data/`, `logs/` or `.env` (deny rules + hook). Ask Om for what you need.

## More context
- Current state: @progress.md
- Architecture: @docs/architecture.md
- Roadmap: ROADMAP.md, decisions: docs/decisions/
