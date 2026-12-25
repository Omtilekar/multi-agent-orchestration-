"""The planner: decides which agents work on a question. It sees only the user's own questions, never an
email or an answer."""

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
    PlanPart,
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
MAX_EARLIER = 2
MAX_EARLIER_CHARS = 300  # the model repeats them in its answer

# "What did Nvidia email me, and what did they announce?": the second part has lost the name.
_POINTS_BACK = re.compile(
    r"\b(?:he|him|his|she|her|they|them|their|it|its|this|that|these|those)\b", re.IGNORECASE
)
_AGENTS = {Topic.INBOX: Specialist.EMAIL, Topic.AI_NEWS: Specialist.NEWS}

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
- other: everything else. Other news, such as politics, general knowledge, calculations, writing or
  translating a text, the weather, a calendar, files and chat apps.

Rules:
- Most questions have one part. Make more parts only if the user asks for different things.
- What a company sent to the user is inbox. What a company does, says or releases is ai_news.
- If somebody may have written to the user about it, such as a reply or an order, it is inbox.

Examples:
"Has the plumber answered?" -> inbox
"What did Samsung send me?" -> inbox
"What is Samsung planning with AI?" -> ai_news
"Explain the story about AI that writes music" -> ai_news
"Who is the president of France?" -> other
"Has the plumber answered, and what time is it in Tokyo?" -> two parts: "Has the plumber answered?" is
inbox, "What time is it in Tokyo?" is other
"""


async def make_plan(run: Run, question: str, context: ChatContext | None = None) -> Plan:
    """With a `context`, the question is part of a chat, and the chat agent gets what is left over."""
    run.begin(AGENT_NAME, question)
    try:
        with run_context(run.run_id):
            plan = await _ask(run, question, context)
    except asyncio.CancelledError:
        run.end_all(TaskStatus.CANCELLED)
        raise
    except Exception as error:
        run.end_all(TaskStatus.FAILED, type(error).__name__)
        raise
    run.end(AGENT_NAME, TaskStatus.PARTIAL if plan.fallback else TaskStatus.DONE)
    return plan


async def _ask(run: Run, question: str, context: ChatContext | None) -> Plan:
    agent = run.agent(AGENT_NAME, _INSTRUCTION, PlanReport, MAX_OUTPUT_TOKENS)
    earlier = ""
    if context and refers_back(question):
        earlier = " ".join(
            turn.question[:MAX_EARLIER_CHARS] for turn in context.recent[-MAX_EARLIER:]
        )
    # As one text: told about a chat, Bonsai sorted nearly every follow-up as "other".
    prompt = f"{earlier} {question}" if earlier else question
    message = prompt
    for _ in range(MAX_ATTEMPTS):
        try:
            report = PlanReport.model_validate_json(await run.ask(agent, message))
            parts = _new_parts(report.parts, question, earlier) if earlier else report.parts
            return _checked(parts, question, in_chat=context is not None, follows=bool(earlier))
        except ValidationError:
            message = f"{prompt}\n\n(Your last plan was not valid. Keep to the given fields.)"
    return Plan(steps=[PlanStep(agent=Specialist.EMAIL, question=question)], fallback=True)


def _new_parts(parts: list[PlanPart], question: str, earlier: str) -> list[PlanPart]:
    """The parts of the new question, without those of the earlier ones. The last part always is one."""
    new, old = _words(question), _words(earlier)
    return [
        part
        for part in parts
        if part is parts[-1] or len(_words(part.question) & new) > len(_words(part.question) & old)
    ]


def _checked(new: list[PlanPart], question: str, *, in_chat: bool, follows: bool) -> Plan:
    """One step per agent. If all parts have the same topic, the agent gets the user's own words, because
    a small model can lose a detail when it repeats them."""
    parts: dict[Topic, list[str]] = {}
    for part in new:
        parts.setdefault(part.topic, []).append(part.question)
    agents = _AGENTS | {Topic.OTHER: Specialist.CHAT} if in_chat else _AGENTS
    not_covered = "" if in_chat else " ".join(parts.get(Topic.OTHER, []))
    if len(parts) == 1:
        parts = {topic: [question] for topic in parts}
    else:
        parts = {
            topic: [_with_context(part, question, follows=follows) for part in texts]
            for topic, texts in parts.items()
        }
    return Plan(
        steps=[
            PlanStep(agent=agents[topic], question=" ".join(questions)[:MAX_GOAL_CHARS])
            for topic, questions in parts.items()
            if topic in agents
        ],
        not_covered=not_covered[:MAX_NOT_COVERED_CHARS] or None,
    )


def _with_context(part: str, question: str, *, follows: bool) -> str:
    """The question is the user's own text, so an agent may see all of it. But if the
    model saw earlier questions, a part must not carry over words from them: another agent answered those."""
    if follows and not _words(part) <= _words(question):
        return question
    return f'{part} (Asked as part of: "{question}")' if _POINTS_BACK.search(part) else part


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))
