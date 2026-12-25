"""The fixed graphs that connect the agents.

A question:  email -> critic -> (try again: email)
A briefing:  email -> critic -> (try again: email) -> synthesizer

The nodes hand emails to each other through `_Steps`, not through ADK events, so that no email text
ends up in ADK's own records.
"""

from __future__ import annotations

import asyncio

from google.adk.events.event import Event
from google.adk.workflow import START, Workflow

from harness.agents import critic, synthesizer
from harness.agents import email as email_agent
from harness.agents.critic import MAX_RETRIES
from harness.agents.run import Run
from harness.llm import run_context
from harness.schemas import Briefing, CriticFlagKind, EmailResult, TaskStatus

_RETRY, _DONE = "retry", "done"


async def answer_question(run: Run, question: str, background: str = "") -> EmailResult:
    """`background` is what was said before, if the question is part of a chat."""
    return await _run_graph(run, _Steps(run, question, background=background), brief=False)


async def sort_mail(run: Run, days: int, notes: str = "") -> EmailResult:
    """What in the mail of the last `days` days needs the user. Like a briefing, but without its opening.
    `notes` are from `harness.memory.notes.for_sorting`."""
    steps = _Steps(run, email_agent.OVERVIEW_QUESTION, days, notes)
    return await _run_graph(run, steps, brief=False)


async def write_briefing(run: Run, days: int) -> Briefing:
    """A briefing on the mail of the last `days` days. 1 is today only."""
    steps = _Steps(run, email_agent.OVERVIEW_QUESTION, days)
    result = await _run_graph(run, steps, brief=True)
    return Briefing(
        day=run.now.date(),
        created_at=run.now,
        run_id=run.run_id,
        days=days,
        overview=steps.overview,
        email=result.model_copy(update={"warnings": [*result.warnings, *steps.warnings]}),
    )


async def _run_graph(run: Run, steps: _Steps, *, brief: bool) -> EmailResult:
    email, check = steps.email, steps.critic  # once: ADK tells nodes apart by object
    done = steps.synthesizer if brief else steps.finish
    graph = Workflow(
        name="briefing" if brief else "question",
        edges=[(START, email, check), (check, {_RETRY: email, _DONE: done})],
    )
    try:
        with run_context(run.run_id):
            await run.ask(graph, "start")
    except asyncio.CancelledError:
        run.end_all(TaskStatus.CANCELLED)
        raise
    except Exception as error:
        run.end_all(TaskStatus.FAILED, type(error).__name__)
        raise
    if steps.result is None:
        raise RuntimeError("the graph ended without a result")
    return steps.result


class _Steps:
    """The nodes of one graph run, and what they have made so far."""

    def __init__(
        self, run: Run, question: str, days: int | None = None, background: str = ""
    ) -> None:
        self._run = run
        self._question = question
        self._reader = email_agent.EmailReader(run, question, days, background)
        self._text = ""
        self._problems: list[str] = []
        self._retries = 0
        self._withheld: set[int] = set()
        self.result: EmailResult | None = None
        self.overview: str | None = None
        self.warnings: list[str] = []

    async def email(self) -> None:
        self._run.begin(email_agent.AGENT_NAME, self._question)
        self._text = await self._reader.read(self._problems)

    async def critic(self) -> Event:
        run, tools = self._run, self._reader.tools
        run.begin(critic.AGENT_NAME, "Check the email agent's answer")
        checked = critic.review(self._text, tools)
        self._problems = checked.problems
        # Now, because a retry can fail the run.
        for number in sorted(tools.withheld.keys() - self._withheld):
            detail = f"{critic.WITHHELD_SUMMARY} {tools.withheld[number]}"
            run.flag(CriticFlagKind.WITHHELD, detail, tools.shown[number].id)
        self._withheld |= tools.withheld.keys()
        for problem in checked.problems:
            run.flag(CriticFlagKind.MISTAKE, f"Draft {self._retries + 1}: {problem}")
        if checked.problems and self._retries < MAX_RETRIES:
            self._retries += 1
            return Event(route=_RETRY)
        if checked.report is None:
            critic.to_result(checked, tools, [], [])  # raises
        doubtful, warnings = await critic.find_orders(run, tools.views(), tools.in_doubt)
        for number in doubtful:
            run.flag(CriticFlagKind.DOUBTFUL, critic.DOUBTFUL_NOTE, tools.shown[number].id)
        for warning in warnings:
            run.flag(CriticFlagKind.WARNING, warning)
        self.result = critic.to_result(checked, tools, doubtful, warnings, run.cleaned)
        run.end(critic.AGENT_NAME, TaskStatus.PARTIAL if warnings else TaskStatus.DONE)
        run.end(
            email_agent.AGENT_NAME,
            TaskStatus.PARTIAL if self.result.left_out else TaskStatus.DONE,
        )
        return Event(route=_DONE)

    async def finish(self) -> None:
        """The end of a question: the checked answer is the result."""

    async def synthesizer(self) -> None:
        assert self.result is not None  # noqa: S101  (the graph runs the critic first)
        self._run.begin(synthesizer.AGENT_NAME, "Write the briefing")
        self.overview, self.warnings = await synthesizer.write_overview(self._run, self.result)
        for warning in self.warnings:
            self._run.flag(CriticFlagKind.WARNING, warning)
        self._run.end(
            synthesizer.AGENT_NAME, TaskStatus.PARTIAL if self.warnings else TaskStatus.DONE
        )
