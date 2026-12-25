"""Runs a plan. Each agent gets only its own part of the user's question.

The agents never see each other's results: an email must not reach the news agent, or decide which
article is requested from a website. So their answers are put side by side by code, not by a model.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from pathlib import Path

from harness.agents.flow import answer_question
from harness.agents.news import answer_from_news
from harness.agents.run import Run
from harness.connectors.news import NewsError, open_news
from harness.llm import run_context
from harness.schemas import EmailResult, NewsAnswer, Plan, Specialist, TaskStatus


@dataclass
class Answer:
    email: EmailResult | None = None
    news: NewsAnswer | None = None
    failures: dict[Specialist, Exception] = field(default_factory=dict)
    """Agents that failed while another one had an answer. Never show or log the message of an error
    that is not one of ours: it can quote an email."""


async def carry_out(run: Run, plan: Plan, fake_news: Path | None = None) -> Answer:
    """One agent after the other, because they share one GPU. Raises only if no agent has an answer."""
    answer = Answer()
    for step in plan.steps:
        try:
            if step.agent is Specialist.EMAIL:
                answer.email = await answer_question(run, step.question)
            else:
                answer.news = await _ask_news(run, step.question, fake_news)
        except Exception as error:
            answer.failures[step.agent] = error
    if answer.failures and answer.email is None and answer.news is None:
        raise next(iter(answer.failures.values()))
    return answer


async def _ask_news(run: Run, question: str, fake_news: Path | None) -> NewsAnswer:
    run.begin(Specialist.NEWS, question)
    answer: NewsAnswer | None = None
    failure: Exception | None = None
    try:
        with run_context(run.run_id):
            async with open_news(run.audit, run.run_id, fake_news) as news:
                # Kept in here: on its way out, the client would wrap an error in a group.
                try:
                    answer = await answer_from_news(run, news, question)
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
