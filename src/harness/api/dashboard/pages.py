"""The lists, and the page of one run, from the records they show."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from itertools import groupby
from urllib.parse import quote, urlencode

from pydantic import BaseModel

from harness.api.dashboard import pictures
from harness.api.dashboard.html import Child, Markup, element, join
from harness.api.dashboard.layout import (
    TITLES,
    Shell,
    View,
    agent_name,
    badge,
    count,
    moment,
    status_with_error,
    took,
)
from harness.core.traces import Trace, build_trace, tasks_by_span
from harness.schemas import (
    CallEntry,
    CallKind,
    CriticFlagKind,
    FlagEntry,
    HistoryPage,
    RunStatus,
    RunSummary,
    SpanRecord,
    StepKind,
    StepStatus,
    Task,
    TaskStatus,
)
from harness.storage.history import UNFINISHED_AFTER

MAX_WORDS_CHARS = 200
MAX_LISTED_GOAL = 200
MAX_STEPS = 300
MAX_DEPTH = 5
NO_GOAL = "No task, only calls"
PERIODS = {"1": "Last 24 hours", "7": "Last 7 days", "30": "Last 30 days", "all": "All"}
DEFAULT_PERIOD = "7"
CALL_STATUSES = ("ok", "error", "cancelled", "abandoned")
STATUSES: dict[View, tuple[str, ...]] = {
    View.RUNS: tuple(RunStatus),
    View.TASKS: (*TaskStatus, RunStatus.UNFINISHED),
    View.CALLS: CALL_STATUSES,
    View.FLAGS: tuple(CriticFlagKind),
}
_ABOUT = {
    View.RUNS: "One run is one question or one briefing. Open it to see who did what.",
    View.TASKS: "The task board: each agent's share of a run.",
    View.CALLS: "Every time an agent used a tool or the model.",
    View.FLAGS: "What the critic found: mistakes in drafts, and emails that try to give orders to an AI.",
}
_HINTS = {
    View.RUNS: "Question, agent, tool, error or run ID",
    View.TASKS: "Goal, agent, error or run ID",
    View.CALLS: "Tool, model, agent, arguments or run ID",
    View.FLAGS: "Sender, subject or finding",
}
type Row = tuple[Child, ...]


@dataclass(frozen=True)
class Filters:
    view: View
    words: str = ""
    search_id: str | None = None
    """Stands for the words in addresses, because browsers save those."""
    period: str = DEFAULT_PERIOD
    status: str | None = None


def runs_page(shell: Shell, filters: Filters, page: HistoryPage[RunSummary]) -> str:
    today = datetime.now().astimezone().date()
    days = [
        join(element("h2", _day(day, today)), run_list(shell, runs))
        for day, runs in groupby(page.entries, lambda run: run.started_at.astimezone().date())
    ]
    return _list_page(shell, filters, page, join(*days))


def tasks_page(shell: Shell, filters: Filters, page: HistoryPage[Task]) -> str:
    rows: list[Row] = []
    for task in page.entries:
        since = task.started_at or task.created_at
        old = task.finished_at is None and datetime.now(UTC) - since > UNFINISHED_AFTER
        rows.append(
            (
                moment(task.created_at),
                element("a", _short(task.goal), href=run_url(shell, task.run_id)),
                agent_name(task.agent),
                status_with_error(RunStatus.UNFINISHED if old else task.status, task.error_type),
                took((task.finished_at - since).total_seconds()) if task.finished_at else "-",
            )
        )
    shown = table(["Created", "Goal", "Agent", "Status", "#Took"], rows)
    return _list_page(shell, filters, page, shown)


def calls_page(shell: Shell, filters: Filters, page: HistoryPage[CallEntry]) -> str:
    return _list_page(shell, filters, page, _call_table(page.entries, shell))


def flags_page(shell: Shell, filters: Filters, page: HistoryPage[FlagEntry]) -> str:
    return _list_page(shell, filters, page, _flag_table(page.entries, shell))


_SETTLED = timedelta(seconds=3)


def run_page(
    shell: Shell,
    run: RunSummary,
    tasks: Sequence[Task],
    calls: Sequence[CallEntry],
    flags: Sequence[FlagEntry],
    spans: Sequence[SpanRecord] = (),
) -> str:
    """Reloads by itself while the run is going on."""
    running = run.status is RunStatus.RUNNING
    # Between two agents a run looks done for a moment, so go on a little longer.
    reload = running or datetime.now(UTC) - run.ended_at < _SETTLED
    tokens = sum((call.prompt_tokens or 0) + (call.output_tokens or 0) for call in calls)
    numbers = [
        ("Took", "still running" if running else took(_seconds(run))),
        ("Tool calls", str(run.tool_calls)),
        ("Model calls", str(run.model_calls)),
        ("Tokens", f"{tokens:,}"),
        ("Critic flags", str(run.flags)),
    ]
    content: list[Child] = [
        element("a", "All runs", href=shell.url("/runs"), class_="back"),
        element("h1", run.goal or NO_GOAL),
        element(
            "p",
            badge(run.status),
            moment(run.started_at),
            element("code", run.run_id),
            class_="facts",
        ),
        element(
            "dl",
            *(element("div", element("dt", name), element("dd", text)) for name, text in numbers),
            class_="figures small",
        ),
        element(
            "div",
            element("h2", "Who worked when"),
            None if reload else element("a", "Replay", href=run_url(shell, run.run_id)),
            shell.play_button(),
            class_="title",
        ),
        element("div", pictures.timeline(run, tasks, calls), class_="scroll chart"),
        element(
            "p",
            element("span", "Task", class_="key task"),
            element("span", "Tool call", class_="key tool"),
            element("span", "Model call", class_="key"),
            element("span", "Failed call", class_="key failed"),
            class_="legend",
        ),
    ]
    if flags:
        content += [element("h2", "What the critic flagged"), _flag_table(flags)]
    if trace := build_trace(spans):
        content += _trace(shell, run, trace, tasks_by_span(tasks, spans))
    elif tasks:  # a run from before there were traces, or one that has just begun
        content += [
            element("h2", "Step by step"),
            element("ol", *_steps(run, tasks), class_="steps"),
        ]
    if calls:
        content.append(
            element(
                "details",
                element("summary", f"All {count(len(calls), 'tool and model call')}"),
                _call_table(calls),
            )
        )
    return shell.page(
        "Run",
        "/runs",
        element("section", *content, class_="band list"),
        reload_after=1 if reload else None,
    )


def list_url(filters: Filters, page: int = 1) -> str:
    values = {
        "search": filters.search_id,
        "period": filters.period if filters.period != DEFAULT_PERIOD else None,
        "status": filters.status,
        "page": str(page) if page > 1 else None,
    }
    query = urlencode({name: value for name, value in values.items() if value})
    return f"/{filters.view}{'?' if query else ''}{query}"


def run_url(shell: Shell, run_id: str) -> str:
    return shell.url(f"/runs/{quote(run_id, safe='')}")


def run_list(shell: Shell, runs: Iterable[RunSummary]) -> Markup:
    return element("ol", *(_run_item(shell, run) for run in runs), class_="runs")


def _run_item(shell: Shell, run: RunSummary) -> Markup:
    facts = [took(_seconds(run)), count(run.tool_calls + run.model_calls, "call")]
    flags = element("span", count(run.flags, "flag"), class_="flags") if run.flags else None
    return element(
        "li",
        element(
            "a",
            moment(run.started_at, only_time=True),
            element("strong", _short(run.goal) if run.goal else NO_GOAL),
            badge(run.status),
            element(
                "span", *(element("span", agent_name(name)) for name in run.agents), class_="path"
            ),
            element("span", flags, " · ".join(facts), class_="facts"),
            href=run_url(shell, run.run_id),
        ),
    )


def _steps(run: RunSummary, tasks: Sequence[Task]) -> Iterable[Markup]:
    for task in tasks:
        started = task.started_at or task.created_at
        old = task.finished_at is None and run.status is RunStatus.UNFINISHED
        seconds = took((task.finished_at - started).total_seconds()) if task.finished_at else None
        yield element(
            "li",
            element("strong", agent_name(task.agent)),
            element("span", task.goal if task.goal != run.goal else "Works on the request above"),
            status_with_error(RunStatus.UNFINISHED if old else task.status, task.error_type),
            element("span", seconds or "-", class_="number"),
        )


def _trace(shell: Shell, run: RunSummary, trace: Trace, tasks: dict[str, Task]) -> list[Child]:
    parts = [
        ("model", "Model at work", trace.model_s),
        ("wait", "Waiting for the model", trace.waited_s),
        ("tool", "Tools", trace.tool_s),
        ("rest", "Everything else", trace.other_s),
    ]
    rows: list[Row] = []
    for shown in trace.steps[:MAX_STEPS]:
        span = shown.span
        start = (span.started_at - trace.started_at).total_seconds()
        task = tasks.get(span.span_id)
        goal = task.goal if task and task.goal != run.goal else None
        name = {
            StepKind.AGENT: agent_name(span.name),
            StepKind.TURN: f"Turn {span.name}",
        }.get(span.kind, span.name)
        fine = span.status is StepStatus.OK
        rows.append(
            (
                element(
                    "div",
                    element("b", name) if span.kind is StepKind.AGENT else name,
                    element("small", _short(goal)) if goal else None,
                    None if fine else status_with_error(span.status, span.error_type),
                    class_=f"depth-{min(shown.depth, MAX_DEPTH)}",
                ),
                pictures.step_bar(span, start, trace.seconds),
                took(start),
                took(span.seconds),
                _number(span.prompt_tokens),
                _number(span.output_tokens),
            )
        )
    left = len(trace.steps) - MAX_STEPS
    agents: list[Row] = [
        (
            agent_name(sums.agent) if sums.agent else "No agent",
            str(sums.model_calls),
            took(sums.model_s),
            f"{sums.prompt_tokens:,}",
            f"{sums.output_tokens:,}",
            str(sums.tool_calls),
            took(sums.tool_s),
        )
        for sums in trace.agents
    ]
    return [
        element("h2", "Where the time went"),
        element("div", pictures.shares([(kind, s) for kind, _, s in parts]), class_="shares"),
        element(
            "p",
            *(
                element("span", f"{name}: {took(seconds)}", class_=f"key {kind}")
                for kind, name, seconds in parts
            ),
            class_="legend",
        ),
        element(
            "div",
            element("h2", "Step by step"),
            element(
                "a",
                "Save as an OpenTelemetry file",
                href=f"{run_url(shell, run.run_id)}/trace.json",
            ),
            class_="title",
        ),
        element(
            "p",
            "An agent has another turn when its draft was sent back, or when its work has several parts.",
            class_="lead",
        ),
        element(
            "div",
            table(["Step", "When", "#Start", "#Took", "#Tokens in", "#Tokens out"], rows),
            class_="trace",
        ),
        element("p", f"And {count(left, 'more step')}. The file has all of them.")
        if left > 0
        else None,
        element("h2", "By agent"),
        table(
            [
                "Agent",
                "#Model calls",
                "#Model time",
                "#Tokens in",
                "#Tokens out",
                "#Tool calls",
                "#Tool time",
            ],
            agents,
        ),
    ]


def _number(value: int | None) -> str:
    return "" if value is None else f"{value:,}"


def _call_table(calls: Iterable[CallEntry], links: Shell | None = None) -> Markup:
    """With `links`, each call leads to its run."""
    rows: list[Row] = [
        (
            moment(call.finished_at),
            call.kind,
            _name(call, links),
            agent_name(call.agent) if call.agent else "-",
            status_with_error(call.status, call.error_type),
            took(call.duration_s),
            element("code", call.args) if call.kind is CallKind.TOOL else _tokens(call),
        )
        for call in calls
    ]
    return table(["Finished", "Kind", "Name", "Agent", "Status", "#Took", "Details"], rows)


def _flag_table(flags: Iterable[FlagEntry], links: Shell | None = None) -> Markup:
    """With `links`, each flag leads to its run."""
    rows: list[Row] = [
        (
            moment(entry.flag.created_at),
            badge(entry.flag.kind),
            element("a", entry.flag.detail, href=run_url(links, entry.flag.run_id))
            if links
            else entry.flag.detail,
            _email(entry),
        )
        for entry in flags
    ]
    return table(["Time", "Kind", "Finding", "Email"], rows)


def _email(entry: FlagEntry) -> Child:
    if entry.email:
        return join(entry.email.subject, element("small", entry.email.sender))
    if entry.flag.email_id:
        return element("small", f"ID {entry.flag.email_id}")
    return "-"


def _name(call: CallEntry, links: Shell | None) -> Child:
    if links and call.run_id:
        return element("a", call.name, href=run_url(links, call.run_id))
    return call.name


def _tokens(call: CallEntry) -> str:
    parts = []
    if call.prompt_tokens is not None:
        parts.append(f"{call.prompt_tokens:,} tokens in")
    if call.output_tokens is not None:
        parts.append(f"{call.output_tokens:,} out")
    if call.queue_wait_s is not None and call.queue_wait_s >= 0.1:
        parts.append(f"waited {took(call.queue_wait_s)} for the GPU")
    return ", ".join(parts) or "-"


def _seconds(run: RunSummary) -> float:
    return (run.ended_at - run.started_at).total_seconds()


def _short(text: str) -> str:
    return text if len(text) <= MAX_LISTED_GOAL else f"{text[: MAX_LISTED_GOAL - 1]}…"


def _day(day: date, today: date) -> str:
    if today - day <= timedelta(days=1):
        return "Today" if day == today else "Yesterday"
    return f"{day:%A} {day.day} {day:%B}"  # %-d does not exist on Windows


def _list_page[Entry: BaseModel](
    shell: Shell, filters: Filters, page: HistoryPage[Entry], shown: Markup
) -> str:
    title = TITLES[filters.view]
    if page.entries:
        found = join(shown, _pager(shell, filters, page))
    else:
        found = element("p", "Nothing found for these filters.", class_="empty")
    return shell.page(
        title,
        f"/{filters.view}",
        element(
            "section",
            element("div", element("h1", title), shell.play_button(), class_="title"),
            element("p", _ABOUT[filters.view], class_="lead"),
            _filter_form(shell, filters),
            element("p", f"{page.total:,} found", class_="count"),
            found,
            class_="band list",
        ),
    )


def _filter_form(shell: Shell, filters: Filters) -> Markup:
    label = "Kind" if filters.view is View.FLAGS else "Status"
    statuses = {"": "All", **{status: status for status in STATUSES[filters.view]}}
    return element(
        "form",
        element("input", type="hidden", name="view", value=filters.view),
        element(
            "label",
            "Search",
            element(
                "input",
                type="search",
                name="words",
                value=filters.words,
                placeholder=_HINTS[filters.view],
                maxlength=MAX_WORDS_CHARS,
                # Else the browser saves the words, or sends them away to check the spelling.
                autocomplete="off",
                spellcheck="false",
            ),
        ),
        _select("Period", "period", PERIODS, filters.period),
        _select(label, "status", statuses, filters.status or ""),
        element("button", "Search", type="submit"),
        element("a", "Clear", href=shell.url(f"/{filters.view}")),
        method="post",
        action=shell.url("/search"),
        role="search",
        class_="filters",
    )


def _select(label: str, name: str, options: dict[str, str], chosen: str) -> Markup:
    shown = [
        element("option", text, value=value, selected="selected" if value == chosen else None)
        for value, text in options.items()
    ]
    return element("label", label, element("select", *shown, name=name))


def _pager[Entry: BaseModel](
    shell: Shell, filters: Filters, page: HistoryPage[Entry]
) -> Markup | None:
    if page.pages == 1:
        return None

    def link(text: str, number: int) -> Markup:
        if not 1 <= number <= page.pages:
            return element("span", text)
        return element("a", text, href=shell.url(list_url(filters, number)))

    return element(
        "nav",
        link("Newer", page.number - 1),
        element("span", f"Page {page.number} of {page.pages}"),
        link("Older", page.number + 1),
        class_="pager",
        aria_label="Pages",
    )


def table(heads: Sequence[str], rows: Iterable[Row]) -> Markup:
    """A name with # in front marks a column of numbers."""
    classes = ["number" if head.startswith("#") else None for head in heads]
    head_cells = [
        element("th", head.lstrip("#"), scope="col", class_=class_)
        for head, class_ in zip(heads, classes, strict=True)
    ]
    body = [
        element(
            "tr",
            *(
                element("td", cell, class_=class_)
                for cell, class_ in zip(row, classes, strict=True)
            ),
        )
        for row in rows
    ]
    table = element("table", element("thead", element("tr", *head_cells)), element("tbody", *body))
    return element("div", table, class_="scroll")
