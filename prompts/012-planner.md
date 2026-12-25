# 012: Planner routes questions to agents

Status: in progress
Branch: claude/project-thread-6n8523
Milestone: M2

## Goal
`uv run harness "<question>"` first asks a planner agent who should work on it: the email agent, the news agent, both, or
nobody. The planner picks the right agents for at least 27 of 30 eval questions on `bonsai-2:9b`.

## Scope
- In:
  - A planner agent without tools that returns a typed plan. Code runs the plan.
  - Answering a question from the AI news: the news agent picks fitting headlines, and at most two are summarized.
  - One answer with a part per agent. If one agent fails, the other part is still shown.
  - A routing eval: 30 questions for the target, and other questions for tuning the prompt.
- Out:
  - Chat, follow-up questions and memory (M4), news in the daily briefing, Slack.
  - Questions where one agent needs what another found. Email content must not reach the news agent.

## Files
- New: `src/harness/agents/planner.py`, `src/harness/agents/dispatch.py`, `src/harness/schemas/plan.py`, `evals/routing.py`,
  `evals/routing.json`, `evals/routing_dev.json`, ADR 0009, tests
- Changed: `src/harness/agents/news.py`, `src/harness/schemas/news.py`, `src/harness/cli.py`, docs

## Acceptance
- [x] At least 27 of 30 eval questions are routed right on Om's PC with `bonsai-2:9b`
- [x] No email content reaches the news agent or a news request, also when a question needs both
- [x] A question for the news needs no Gmail sign-in
- [x] A plan the harness cannot use falls back to the email agent, and says so
- [x] ruff, mypy, pytest green

## Completion report
- **Changed:** the files listed above.
- **Tested:** ruff, mypy and pytest (fakes, a stub Ollama and a real MCP server process). On Om's PC with `bonsai-2:9b`:
  27 of 30 target questions and 20 of 20 tuning questions, one run each, and whole questions with `--fake`.
- **Reviewed:** code-reviewer and security-auditor, no critical findings.
- **Changed on the way:** the first version of the planner listed agents and got 11 of 20 tuning questions right. It now sorts
  the parts of a question by topic.
- **Not tried:** real Gmail and the real news sites through the planner.
