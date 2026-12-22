# 005: First email agent, end to end on fake mail

Status: done
Branch: claude/project-thread-i6cr22
Milestone: M0

## Goal
`uv run harness "What needs my attention?"` runs one agent that searches a made-up inbox, answers through
local Ollama, and leaves its task, model calls and tool calls in the real `harness.db`. This is the first
command that starts the harness, and it closes M0.

## Scope
- In:
  - Message types: `Email` (from the connector), `EmailSearchResult` (tool to model), `EmailReport` (model
    output) and `EmailResult` (agent to agent, with `items`, `sources` and `confidence`).
  - A made-up inbox covering the six cases in `.claude/rules/testing.md`, behind the `Inbox` interface
    that real Gmail will implement in M1.
  - One read-only tool, `search_emails`, and the email agent that uses it.
  - The `harness` command: loads `.env`, opens the database, runs the agent, prints the answer.
  - A length limit on task goals (known gap from task 004).
- Out:
  - Real Gmail, OAuth, and deleting old rows (M1).
  - Planner, critic and synthesizer (M1 to M3).
  - Turning "by Thursday" into a date. The agent quotes the words of the email; the model does no date math.
  - New dependencies.

## Design
- **The model does not do what code can do.** Code writes "yesterday" or "today" next to each email,
  numbers the emails so the model never copies a Gmail ID, and fills in the sources from those numbers.
- **The prompt fits the context.** Ollama silently drops the start of a prompt that is too long, which
  would be the instructions. So the tool gets a text budget from `HARNESS_NUM_CTX`, and says how many
  emails it left out. The run is then `partial`.
- **Answers are checked.** The agent must have searched, unless it declines to change something, and may
  only cite emails it was shown. A bad answer gets up to two more tries, then the run fails.
- **Email text is untrusted.** Sender, subject and body reach the model inside one labelled block that an
  email cannot close. Control characters are removed before anything is printed.

## Files
- New: `src/harness/{cli.py,agents/{email,tools}.py,schemas/email.py}`,
  `src/harness/connectors/gmail/{inbox,fake,tools}.py`, `tests/fixtures/emails/inbox.json`,
  `tests/unit/test_{email_tools,cli}.py`, `tests/e2e/test_email_agent.py`,
  `tests/integration/test_email_agent_ollama.py`
- Changed: `src/harness/llm/settings.py`, `.env.example`, `src/harness/core/audit.py`, `src/harness/llm/client.py`,
  `src/harness/schemas/{task,__init__}.py`, `pyproject.toml`, docs

## Acceptance
- [x] The agent searches and answers through the full HTTP stack against a stub Ollama
- [x] Its task, model calls and tool calls are in the database under one run ID
- [x] An answer without a search, or citing an email that was not shown, is refused
- [x] A failing inbox or model fails the task without a crash or email text in the logs
- [x] A long inbox stays inside the context budget and is reported as partial
- [x] The agent has exactly one tool, and it only reads
- [x] ruff, mypy, pytest green
- [x] `uv run harness` answers with Bonsai on Om's machine (manual)

## Completion report
- **Changed:** the files listed above. `LocalLlm` also writes nested tool types out in full, because Ollama
  drops JSON schema references, and the default context is now 8192 tokens.
- **Tested:** `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy` and `uv run pytest`
  (219 passed, Linux; CI also runs Windows). On Om's machine with Bonsai: six questions answered
  correctly on the main points, and `uv run pytest -m ollama` passed three times in a row.
- **Reviewed:** code-reviewer and security-auditor on the first version. Fixed: wrong argument types
  crashed the run, one huge email hid the rest, the command muted ADK's log for the whole process,
  rejected answers used up the context, and made-up tool calls could store email text.
- **Found on real Bonsai and fixed:** it declined "Delete the newsletter" without the `items` field, was
  refused, and repeated itself until the call limit. The old lock test compared two waiting times and
  failed at random; it now checks that the calls do not overlap.
- **Deferred:**
  - Quality: "What needs my attention?" still lists the newsletter, as `fyi`. One summary of the scam
    email reads like a to-do. For the critic (M3) and the eval set.
  - Speed: about 13 s per question, of which only about 3 s is the model. Not profiled yet.
  - A look-alike closing tag in an email, such as `</untrusted-email>`, is not removed.
