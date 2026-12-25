"""The planner: decides which agents work on a question. It sees only the question, never an email."""

from __future__ import annotations

import asyncio
import re

from pydantic import ValidationError

from harness.agents.run import Run
from harness.llm import run_context
from harness.memory import refers_back
from harness.schemas import (
    MAX_GOAL_CHARS,
    ChatContext,
    Plan,
    PlanReport,
    PlanStep,
    Specialist,
    TaskStatus,
    Topic,
)

AGENT_NAME = "planner"
MAX_ATTEMPTS = 2
MAX_OUTPUT_TOKENS = 768  # the longest question fits in twice
MAX_NOT_COVERED_CHARS = 200

# "What did Nvidia email me, and what did they announce?": the second part has lost the name.
_POINTS_BACK = re.compile(
    r"\b(?:he|him|his|she|her|they|them|their|it|its|this|that|these|those)\b", re.IGNORECASE
)
# About the chat itself, so another agent has nothing to look up.
_CONVERSATION = re.compile(
    r"\b(?:thanks|thank you|remember|shorter|simply|simpler|did i (?:ask|say|tell)|"
    r"you (?:say|said|tell|told|mean|meant)|put (?:that|this|it)|in (?:one|a) (?:short )?sentence)\b"
    r"|^(?:say|repeat|hello|hi|great|ok|okay)\b",
    re.IGNORECASE,
)
_AGENTS = {
    Topic.INBOX: Specialist.EMAIL,
    Topic.AI_NEWS: Specialist.NEWS,
    Topic.SLACK: Specialist.SLACK,
}

# The examples must not be in evals/, or the score says nothing about new questions.
_INSTRUCTION = """\
You are the planner of a personal assistant. You split the user's question into its parts and sort each
part by topic. You do not answer the question.

Topics:
- inbox: the user's own email. What people, companies and programs wrote to the user, what waits for an
  answer, deadlines, invitations, bills, offers and newsletters in it. Also requests to delete, answer or
  change an email.
- ai_news: public news about artificial intelligence. AI models, products, companies, research and laws,
  and questions about one such story or article.
- slack: the user's messages in Slack. Only if the question names Slack, a channel, a thread, a direct
  message or the team chat. Also requests to post or answer there.
- other: everything else. Other news, such as politics, general knowledge, calculations, writing or
  translating a text, the weather, a calendar, files and other chat apps.

Rules:
- Most questions have one part. Make more parts only if the user asks for different things.
- What a company sent to the user is inbox. What a company does, says or releases is ai_news.
- If somebody may have written to the user about it, such as a reply or an order, it is inbox.

Examples:
"Has the plumber answered?" -> inbox
"What did Samsung send me?" -> inbox
"What is Samsung planning with AI?" -> ai_news
"Explain the story about AI that writes music" -> ai_news
"What is new in the marketing channel?" -> slack
"Did anybody mention me on Slack?" -> slack
"Who is the president of France?" -> other
"Has the plumber answered, and what time is it in Tokyo?" -> two parts: "Has the plumber answered?" is
inbox, "What time is it in Tokyo?" is other
"""


async def make_plan(run: Run, question: str, context: ChatContext | None = None) -> Plan:
    """With a `context`, the question is part of a chat. The model gets the question alone also then: told
    about earlier ones, Bonsai sorted follow-ups worse."""
    run.begin(AGENT_NAME, question)
    try:
        with run_context(run.run_id):
            plan = await _ask(run, question)
            if context is not None and not plan.fallback:
                plan = _for_chat(plan, question, context)
    except asyncio.CancelledError:
        run.end_all(TaskStatus.CANCELLED)
        raise
    except Exception as error:
        run.end_all(TaskStatus.FAILED, type(error).__name__)
        raise
    run.end(AGENT_NAME, TaskStatus.PARTIAL if plan.fallback else TaskStatus.DONE)
    return plan


def _for_chat(plan: Plan, question: str, context: ChatContext) -> Plan:
    """Who gets what the model could not place. A follow-up such as "And Raj?" goes to the agents that
    answered before, and anything else to the chat agent."""
    if plan.steps:
        if not plan.not_covered:
            return plan
        rest = PlanStep(agent=Specialist.CHAT, question=plan.not_covered)
        return Plan(steps=[*plan.steps, rest])
    agents = []
    if context.recent and refers_back(question) and not _CONVERSATION.search(question):
        last = context.recent[-1]
        agents += [Specialist.EMAIL] if last.email else []
        agents += [Specialist.NEWS] if last.news else []
        agents += [Specialist.SLACK] if last.slack else []
    return Plan(
        steps=[PlanStep(agent=agent, question=question) for agent in agents or [Specialist.CHAT]]
    )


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
    """One step per agent. If all parts have the same topic, the agent gets the user's own words, because
    a small model can lose a detail when it repeats them."""
    parts: dict[Topic, list[str]] = {}
    for part in report.parts:
        parts.setdefault(part.topic, []).append(part.question)
    not_covered = " ".join(parts.get(Topic.OTHER, []))
    if len(parts) == 1:
        parts = {topic: [question] for topic in parts}
    else:
        parts = {
            topic: [_with_context(part, question) for part in texts]
            for topic, texts in parts.items()
        }
    return Plan(
        steps=[
            PlanStep(agent=_AGENTS[topic], question=" ".join(questions)[:MAX_GOAL_CHARS])
            for topic, questions in parts.items()
            if topic in _AGENTS
        ],
        not_covered=not_covered[:MAX_NOT_COVERED_CHARS] or None,
    )


def _with_context(part: str, question: str) -> str:
    """The question is the user's own text, so an agent may see all of it."""
    return f'{part} (Asked as part of: "{question}")' if _POINTS_BACK.search(part) else part
