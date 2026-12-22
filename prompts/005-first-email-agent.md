# 005: First email agent, end to end on fake mail

Status: in progress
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
- Changed: `src/harness/core/audit.py`, `src/harness/llm/client.py`,
  `src/harness/schemas/{task,__init__}.py`, `pyproject.toml`, docs

## Acceptance
- [ ] The agent searches and answers through the full HTTP stack against a stub Ollama
- [ ] Its task, model calls and tool calls are in the database under one run ID
- [ ] An answer without a search, or citing an email that was not shown, is refused
- [ ] A failing inbox or model fails the task without a crash or email text in the logs
- [ ] A long inbox stays inside the context budget and is reported as partial
- [ ] The agent has exactly one tool, and it only reads
- [ ] ruff, mypy, pytest green
- [ ] `uv run harness` answers with Bonsai on Om's machine (manual)

## Completion report
