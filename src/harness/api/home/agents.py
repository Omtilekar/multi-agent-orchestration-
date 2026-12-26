"""The Agents tab of the technical mode: what each agent does, and the pages of the dashboard."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from harness.api.dashboard import pages as lists
from harness.api.dashboard.app import Dashboard, Response
from harness.api.dashboard.html import Child, Markup, element, join
from harness.api.dashboard.layout import TITLES, Shell, agent_name, badge, moment, took
from harness.api.home.pages import AGENTS_PATH, RELOAD_WHILE_BUSY_S, Frame, title
from harness.api.home.protection import PAGE, protection_page, recently_stopped
from harness.core.github_update import AGENT as GITHUB_UPDATE
from harness.schemas import AgentActivity, HistoryTotals, RunStatus, RunSummary, TaskStatus
from harness.storage import Database, HistoryRepository, Search

STYLE = "/agents.css"
PERIOD = timedelta(days=7)
RELOAD_S = 10
MAX_RUNS = 6
_ABOUT = {
    "email": "Sorts the mail by importance, and answers questions about it",
    "critic": "Checks what other agents say, and looks for orders to an AI in mail and messages",
    "alike": "Compares new mail with mail that you marked as important or not",
    "relevance": "Checks whether a note of yours says that an important mail does not concern you",
    "summary": "Sums up a mail when you open it",
    "reply": "Drafts replies to mail",
    "meetings": "Looks for meetings that people suggest in a mail",
    "memory": "Suggests a note about the sender of a mail, when you ask for one",
    "search": "Answers a question from the mail, messages and notes that fit it best, and names them",
    "news": "Reads the AI news and sums up articles",
    "slack": "Answers questions about Slack in the terminal",
    "github": "Collects what is new on GitHub. Code only, no AI",
    "planner": "Picks the agents for a question in the terminal",
    "chat": "Remembers earlier chats in the terminal",
    "synthesizer": "Writes the opening of the daily briefing",
}


@dataclass(frozen=True)
class HomeShell(Shell):
    """Puts the pages of the dashboard into the frame of the home page."""

    base: str = AGENTS_PATH
    frame: Callable[[], Frame] = field(kw_only=True)

    def page(
        self, title: str, current: str | None, *content: Child, reload_after: int | None = None
    ) -> str:
        names = {"/": "Agents", PAGE: "Protection"}
        names |= {f"/{view}": name for view, name in TITLES.items()}
        links = [
            element(
                "a",
                name,
                href=self.url(url).removesuffix("/"),
                aria_current="page" if url == current else None,
            )
            for url, name in names.items()
        ]
        return self.frame().page(
            title,
            element(
                "div",
                element("nav", *links, aria_label="Pages about the agents"),
                *content,
                class_="agents live" if reload_after == 1 else "agents",
            ),
            reload_after=reload_after,
            style=STYLE,
        )


class AgentPages:
    def __init__(self, database: Database, frame: Callable[[], Frame]) -> None:
        self._shell = HomeShell(frame=frame)
        self._history = HistoryRepository(database)
        self._dashboard = Dashboard(database, shell=self._shell)

    def get(self, target: str) -> Response:
        """`target` is what comes after `/agents`."""
        if target.partition("?")[0] in ("", "/"):
            return self._dashboard.read(lambda: Response(200, self._overview()))
        if target.partition("?")[0] == PAGE:
            return self._dashboard.read(lambda: Response(200, self._protection()))
        return self._dashboard.get(target)

    def _protection(self) -> str:
        desk = self._shell.frame().desk
        found = desk.mails.value.emails if desk.mails.value else []
        mails = {email.id: (email, f"/mail/{desk.key(email.id)}") for email in found}
        return protection_page(self._shell, recently_stopped(self._history), mails)

    def takes(self, target: str) -> bool:
        return target == "/search"

    def post(self, target: str, form: Mapping[str, str]) -> Response:
        return self._dashboard.post(target, form)

    def _overview(self) -> str:
        since = datetime.now().astimezone() - PERIOD
        agents = self._history.agents(since)
        # Without those that only fetched something, because every refresh makes several.
        found = self._history.runs(Search(since=since)).entries
        runs = [run for run in found if set(run.agents) - {GITHUB_UPDATE}]
        totals = self._history.totals(since)
        works = any(agent.status == TaskStatus.RUNNING for agent in agents)
        return self._shell.page(
            "Agents",
            "/",
            title("Agents", "The last 7 days"),
            _figures(totals),
            element("section", self._table(agents), class_="card"),
            _latest(self._shell, runs[:MAX_RUNS]) if runs else None,
            reload_after=RELOAD_WHILE_BUSY_S if works else RELOAD_S,
        )

    def _table(self, agents: Sequence[AgentActivity]) -> Markup:
        rows: list[lists.Row] = [
            (
                _who(agent.agent),
                _state(agent),
                join(
                    element("a", agent.goal, href=lists.run_url(self._shell, agent.run_id)),
                    element("small", moment(agent.active_at)),
                ),
                str(agent.tasks),
                str(agent.failed),
                "-" if agent.average_s is None else took(agent.average_s),
            )
            for agent in agents
        ]
        seen = {agent.agent for agent in agents}
        rows += [
            (_who(name), element("span", "Not used", class_="unused"), "-", "0", "0", "-")
            for name in _ABOUT
            if name not in seen
        ]
        heads = ["Agent", "Now", "Latest task", "#Tasks", "#Failed", "#Average time"]
        return lists.table(heads, rows)


def _who(name: str) -> Markup:
    return join(element("b", agent_name(name)), element("small", _ABOUT.get(name)))


def _state(agent: AgentActivity) -> Markup:
    if agent.status in (TaskStatus.RUNNING, TaskStatus.QUEUED):
        return badge(agent.status)
    if agent.status in (TaskStatus.FAILED, RunStatus.UNFINISHED):
        return join("Idle", element("small", "Last task: ", badge(agent.status)))
    return join("Idle")


def _figures(totals: HistoryTotals) -> Markup:
    numbers = {
        "Runs": totals.runs,
        "Failed runs": sum(day.failed for day in totals.days),
        "Model calls": totals.model_calls,
        "Tool calls": totals.tool_calls,
        "Mails kept from the AI": totals.withheld,
    }
    return element(
        "dl",
        *(
            element("div", element("dt", name), element("dd", f"{number:,}"))
            for name, number in numbers.items()
        ),
        class_="figures small",
    )


def _latest(shell: Shell, runs: Sequence[RunSummary]) -> Markup:
    return element(
        "section",
        element("h2", "Latest runs"),
        lists.run_list(shell, runs),
        element("a", "All runs", href=shell.url("/runs"), class_="more"),
        class_="card",
    )
