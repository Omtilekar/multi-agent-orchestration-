"""The planner: decides which agents work on a question. It sees only the question, never an email."""

from __future__ import annotations

import asyncio

from pydantic import ValidationError

from harness.agents.run import Run
from harness.llm import run_context
from harness.schemas import MAX_GOAL_CHARS, Plan, PlanReport, PlanStep, Specialist, TaskStatus

AGENT_NAME = "planner"
MAX_ATTEMPTS = 2
MAX_OUTPUT_TOKENS = 768  # the longest question fits in twice
MAX_NOT_COVERED_CHARS = 200

_AGENTS = {
    Specialist.EMAIL: "searches the user's own inbox. It knows what people, companies and programs wrote "
    "to the user, and which emails need attention. It also takes requests to delete, answer or change "
    "email, and explains that it can only read.",
    Specialist.NEWS: "reads this week's public news about artificial intelligence: AI models, AI "
    "companies, AI research and AI laws. It has no other news.",
}

_INSTRUCTION = f"""\
You are the planner of a personal assistant. You decide which agents work on the user's question. You do
not answer the question yourself.

Agents:
{"\n".join(f"- {agent}: {text}" for agent, text in _AGENTS.items())}

Rules:
- Choose only the agents that the question needs. That is usually one.
- Choose both only if the user asks for something from their inbox and also for something from the news.
- The name of a company does not decide it. What the company sent to the user is for email. What it
  released or announced to the world is for news.
- The agents cannot see a calendar, files, chat apps, the weather or other websites, and they do not
  answer general questions or write texts. Leave steps empty for such a question.
- If only a part of the question is for an agent, plan that part, and put the rest in not_covered.
"""


async def make_plan(run: Run, question: str) -> Plan:
    run.begin(AGENT_NAME, question)
    try:
        with run_context(run.run_id):
            plan = await _ask(run, question)
    except asyncio.CancelledError:
        run.end_all(TaskStatus.CANCELLED)
        raise
    except Exception as error:
        run.end_all(TaskStatus.FAILED, type(error).__name__)
        raise
    run.end(AGENT_NAME, TaskStatus.PARTIAL if plan.fallback else TaskStatus.DONE)
    return plan


async def _ask(run: Run, question: str) -> Plan:
    agent = run.agent(AGENT_NAME, _INSTRUCTION, PlanReport, MAX_OUTPUT_TOKENS)
    message = question
    for _ in range(MAX_ATTEMPTS):
        try:
            return _checked(PlanReport.model_validate_json(await run.ask(agent, message)), question)
        except ValidationError:
            message = f"{question}\n\n(Your last plan was not valid. Keep to the given fields.)"
    return Plan(steps=[PlanStep(agent=Specialist.EMAIL, question=question)], fallback=True)


def _checked(report: PlanReport, question: str) -> Plan:
    """One step per agent. An agent that works alone gets the user's own words, because a small model
    can lose a detail when it repeats them."""
    parts: dict[Specialist, list[str]] = {}
    for step in report.steps:
        parts.setdefault(step.agent, []).append(step.question)
    alone = len(parts) == 1
    return Plan(
        steps=[
            PlanStep(
                agent=agent,
                question=question if alone else " ".join(questions)[:MAX_GOAL_CHARS],
            )
            for agent, questions in parts.items()
        ],
        not_covered=(report.not_covered or "").strip()[:MAX_NOT_COVERED_CHARS] or None,
    )
