"""Runs a plan. Each agent gets only its own part of the user's question.

The agents never see each other's results: an email or a Slack message must not reach the news agent, or decide which
article is requested from a website. So their answers are put side by side by code, not by a model.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from harness.agents.chat import answer_from_chats, for_email, for_news, for_slack
from harness.agents.flow import answer_question
from harness.agents.news import answer_from_news
from harness.agents.run import Run
from harness.agents.slack import answer_from_slack
from harness.connectors.news import NewsError, open_news
from harness.llm import run_context
from harness.schemas import (
    ChatAnswer,
    ChatContext,
    EmailResult,
    NewsAnswer,
    Plan,
    SlackResult,
    Specialist,
    TaskStatus,
)


@dataclass
class Answer:
    email: EmailResult | None = None
    news: NewsAnswer | None = None
    chat: ChatAnswer | None = None
    slack: SlackResult | None = None
    failures: dict[Specialist, Exception] = field(default_factory=dict)
    """Agents that failed while another one had an answer. Never show or log the message of an error
    that is not one of ours: it can quote an email."""


async def carry_out(
    run: Run, plan: Plan, fake_news: Path | None = None, context: ChatContext | None = None
) -> Answer:
    """One agent after the other, because they share one GPU. Raises only if no agent has an answer.
    `context` is what was said before, if the question is part of a chat."""
    context = context or ChatContext()
    answer = Answer()
    for step in plan.steps:
        try:
            if step.agent is Specialist.EMAIL:
                answer.email = await answer_question(
                    run, step.question, for_email(run, context, step.question)
                )
            elif step.agent is Specialist.SLACK:
                answer.slack = await answer_from_slack(
                    run, step.question, for_slack(run, context, step.question)
                )
            elif step.agent is Specialist.CHAT:
                chat = await _ask_chat(run, step.question, context)
                if chat.look_in_email and Specialist.EMAIL not in plan.agents:
                    # The planner misses questions such as "What does Sofia want?".
                    answer.email = await answer_question(
                        run, step.question, for_email(run, context, step.question)
                    )
                else:
                    answer.chat = chat
            else:
                answer.news = await _ask_news(
                    run, step.question, fake_news, for_news(context, step.question)
                )
        except Exception as error:
            answer.failures[step.agent] = error
    if answer.failures and not (answer.email or answer.news or answer.chat or answer.slack):
        raise next(iter(answer.failures.values()))
    return answer


async def _ask_chat(run: Run, question: str, context: ChatContext) -> ChatAnswer:
    run.begin(Specialist.CHAT, question)
    try:
        with run_context(run.run_id):
            answer = await answer_from_chats(run, question, context)
    except asyncio.CancelledError:
        run.end_all(TaskStatus.CANCELLED)
        raise
    except Exception as error:
        run.end_all(TaskStatus.FAILED, type(error).__name__)
        raise
    run.end(Specialist.CHAT, TaskStatus.DONE)
    return answer


async def _ask_news(run: Run, question: str, fake_news: Path | None, background: str) -> NewsAnswer:
    run.begin(Specialist.NEWS, question)
    answer: NewsAnswer | None = None
    failure: Exception | None = None
    try:
        with run_context(run.run_id):
            async with open_news(run.audit, run.run_id, fake_news) as news:
                # Kept in here: on its way out, the client would wrap an error in a group.
                try:
                    answer = await answer_from_news(run, news, question, background)
                except Exception as error:
                    failure = error
    except asyncio.CancelledError:
        run.end_all(TaskStatus.CANCELLED)
        raise
    except Exception as error:
        # If there is an answer already, the server only failed to stop.
        if answer is None and failure is None:
            failure = NewsError(f"the news server did not start: {type(error).__name__}")
    if answer is None:
        failure = failure or NewsError("no answer")
        run.end_all(TaskStatus.FAILED, type(failure).__name__)
        raise failure
    partial = answer.warnings or answer.failed_sources
    run.end(Specialist.NEWS, TaskStatus.PARTIAL if partial else TaskStatus.DONE)
    return answer
