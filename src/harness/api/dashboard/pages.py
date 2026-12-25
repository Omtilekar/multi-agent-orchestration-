"""The pages of the dashboard, from the records they show."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from urllib.parse import quote, urlencode

from pydantic import BaseModel

from harness.api.dashboard.html import Child, Markup, element, join
from harness.schemas import (
    CallEntry,
    CallKind,
    CriticFlagKind,
    FlagEntry,
    HistoryPage,
    RunStatus,
    RunSummary,
    Task,
    TaskStatus,
)
from harness.storage.history import UNFINISHED_AFTER

MAX_WORDS_CHARS = 200
MAX_LISTED_GOAL = 200
NO_GOAL = "No task, only calls"
PERIODS = {"1": "Last 24 hours", "7": "Last 7 days", "30": "Last 30 days", "all": "All"}
DEFAULT_PERIOD = "7"


class View(StrEnum):
    """The lists. The value is also the address."""

    RUNS = "runs"
    TASKS = "tasks"
    CALLS = "calls"
    FLAGS = "flags"


TITLES = {
    View.RUNS: "Runs",
    View.TASKS: "Tasks",
    View.CALLS: "Audit log",
    View.FLAGS: "Critic flags",
}
CALL_STATUSES = ("ok", "error", "cancelled", "abandoned")
STATUSES: dict[View, tuple[str, ...]] = {
    View.RUNS: tuple(RunStatus),
    View.TASKS: (*TaskStatus, RunStatus.UNFINISHED),
    View.CALLS: CALL_STATUSES,
    View.FLAGS: tuple(CriticFlagKind),
}
_HINTS = {
    View.RUNS: "Question, agent, tool, error or run ID",
    View.TASKS: "Goal, agent, error or run ID",
    View.CALLS: "Tool, model, agent, arguments or run ID",
    View.FLAGS: "Sender, subject or finding",
}
# The mark is there for people who do not see the colors apart.
_LOOKS = {
    "ok": ("good", "✓"),
    "done": ("good", "✓"),
    "running": ("busy", "▶"),
    "queued": ("quiet", "○"),
    "partial": ("warning", "~"),
    "unfinished": ("warning", "?"),
    "failed": ("critical", "✕"),
    "error": ("critical", "✕"),
    "cancelled": ("quiet", "-"),
    "abandoned": ("quiet", "-"),
    "withheld": ("critical", "!"),
    "doubtful": ("warning", "!"),
    "mistake": ("quiet", "↺"),
    "warning": ("warning", "!"),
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


def runs_page(filters: Filters, page: HistoryPage[RunSummary]) -> str:
    rows: list[Row] = [
        (
            _time(run.started_at),
            element("a", _short(run.goal) if run.goal else NO_GOAL, href=_run_url(run.run_id)),
            ", ".join(run.agents) or "-",
            _badge(run.status),
            _took((run.ended_at - run.started_at).total_seconds()),
            str(run.tool_calls),
            str(run.model_calls),
            str(run.flags or "-"),
        )
        for run in page.entries
    ]
    heads = [
        "Started",
        "Request",
        "Agents",
        "Status",
        "#Took",
        "#Tool calls",
        "#Model calls",
        "#Flags",
    ]
    return _list_page(filters, page, heads, rows)


def tasks_page(filters: Filters, page: HistoryPage[Task]) -> str:
    return _list_page(filters, page, *_task_table(page.entries, link=True))


def calls_page(filters: Filters, page: HistoryPage[CallEntry]) -> str:
    return _list_page(filters, page, *_call_table(page.entries, link=True))


def flags_page(filters: Filters, page: HistoryPage[FlagEntry]) -> str:
    return _list_page(filters, page, *_flag_table(page.entries, link=True))


def run_page(
    run: RunSummary, tasks: Sequence[Task], calls: Sequence[CallEntry], flags: Sequence[FlagEntry]
) -> str:
    took = _took((run.ended_at - run.started_at).total_seconds())
    facts = [
        ("Status", _badge(run.status)),
        ("Started", _time(run.started_at)),
        ("Took", took),
        ("Run ID", element("code", run.run_id)),
    ]
    content = [
        element("h1", run.goal or NO_GOAL),
        element("dl", *(join(element("dt", name), element("dd", fact)) for name, fact in facts)),
    ]
    sections: list[tuple[str, tuple[list[str], list[Row]], str]] = [
        ("Critic flags", _flag_table(flags, link=False), "The critic flagged nothing."),
        ("Tasks", _task_table(tasks, link=False), "This run had no tasks."),
        ("Tool and model calls", _call_table(calls, link=False), "No calls."),
    ]
    for title, (heads, rows), empty in sections:
        content.append(element("h2", title))
        content.append(_table(heads, rows) if rows else element("p", empty, class_="empty"))
    return _document("Run", None, *content)


def message_page(title: str, text: str) -> str:
    return _document(title, None, element("h1", title), element("p", text))


def list_url(filters: Filters, page: int = 1) -> str:
    values = {
        "search": filters.search_id,
        "period": filters.period if filters.period != DEFAULT_PERIOD else None,
        "status": filters.status,
        "page": str(page) if page > 1 else None,
    }
    query = urlencode({name: value for name, value in values.items() if value})
    return f"/{filters.view}{'?' if query else ''}{query}"


def _run_url(run_id: str) -> str:
    return f"/runs/{quote(run_id, safe='')}"


def _task_table(tasks: Iterable[Task], *, link: bool) -> tuple[list[str], list[Row]]:
    rows: list[Row] = []
    for task in tasks:
        since = task.started_at or task.created_at
        old = task.finished_at is None and datetime.now(UTC) - since > UNFINISHED_AFTER
        rows.append(
            (
                _time(task.created_at),
                element("a", _short(task.goal), href=_run_url(task.run_id)) if link else task.goal,
                task.agent,
                _status(RunStatus.UNFINISHED if old else task.status, task.error_type),
                _took((task.finished_at - since).total_seconds()) if task.finished_at else "-",
            )
        )
    return ["Created", "Goal", "Agent", "Status", "#Took"], rows


def _call_table(calls: Iterable[CallEntry], *, link: bool) -> tuple[list[str], list[Row]]:
    rows: list[Row] = [
        (
            _time(call.finished_at),
            call.kind,
            _name(call, link=link),
            call.agent or "-",
            _status(call.status, call.error_type),
            _took(call.duration_s),
            element("code", call.args) if call.kind is CallKind.TOOL else _tokens(call),
        )
        for call in calls
    ]
    return ["Finished", "Kind", "Name", "Agent", "Status", "#Took", "Details"], rows


def _flag_table(flags: Iterable[FlagEntry], *, link: bool) -> tuple[list[str], list[Row]]:
    rows: list[Row] = [
        (
            _time(entry.flag.created_at),
            _badge(entry.flag.kind),
            element("a", entry.flag.detail, href=_run_url(entry.flag.run_id))
            if link
            else entry.flag.detail,
            _email(entry),
        )
        for entry in flags
    ]
    return ["Time", "Kind", "Finding", "Email"], rows


def _email(entry: FlagEntry) -> Child:
    if entry.email:
        return join(entry.email.subject, element("small", entry.email.sender))
    if entry.flag.email_id:
        return element("small", f"ID {entry.flag.email_id}")
    return "-"


def _name(call: CallEntry, *, link: bool) -> Child:
    if link and call.run_id:
        return element("a", call.name, href=_run_url(call.run_id))
    return call.name


def _tokens(call: CallEntry) -> str:
    parts = []
    if call.prompt_tokens is not None:
        parts.append(f"{call.prompt_tokens:,} tokens in")
    if call.output_tokens is not None:
        parts.append(f"{call.output_tokens:,} out")
    if call.queue_wait_s is not None and call.queue_wait_s >= 0.1:
        parts.append(f"waited {_took(call.queue_wait_s)} for the GPU")
    return ", ".join(parts) or "-"


def _short(text: str) -> str:
    return text if len(text) <= MAX_LISTED_GOAL else f"{text[: MAX_LISTED_GOAL - 1]}…"


def _status(status: str, error_type: str | None) -> Markup:
    return join(_badge(status), element("small", error_type) if error_type else None)


def _badge(status: str) -> Markup:
    look, mark = _LOOKS.get(status, ("quiet", "?"))
    return element(
        "span", element("span", mark, aria_hidden="true"), status, class_=f"badge {look}"
    )


def _time(moment: datetime) -> Markup:
    local = moment.astimezone()
    return element("time", f"{local:%Y-%m-%d %H:%M:%S}", datetime=moment.isoformat())


def _took(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min {rest} s"


def _list_page[Entry: BaseModel](
    filters: Filters,
    page: HistoryPage[Entry],
    heads: Sequence[str],
    rows: Sequence[Row],
) -> str:
    title = TITLES[filters.view]
    if rows:
        found: Markup = join(_table(heads, rows), _pager(filters, page))
    else:
        found = element("p", "Nothing found for these filters.", class_="empty")
    count = f"{page.total:,} found"
    return _document(
        title,
        filters.view,
        element("h1", title),
        _filter_form(filters),
        element("p", count, class_="count"),
        found,
    )


def _filter_form(filters: Filters) -> Markup:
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
                maxlength=str(MAX_WORDS_CHARS),
                # Else the browser saves the words, or sends them away to check the spelling.
                autocomplete="off",
                spellcheck="false",
            ),
        ),
        _select("Period", "period", PERIODS, filters.period),
        _select(label, "status", statuses, filters.status or ""),
        element("button", "Search", type="submit"),
        element("a", "Clear", href=f"/{filters.view}"),
        method="post",
        action="/search",
        role="search",
    )


def _select(label: str, name: str, options: dict[str, str], chosen: str) -> Markup:
    shown = [
        element("option", text, value=value, selected="selected" if value == chosen else None)
        for value, text in options.items()
    ]
    return element("label", label, element("select", *shown, name=name))


def _pager[Entry: BaseModel](filters: Filters, page: HistoryPage[Entry]) -> Markup | None:
    if page.pages == 1:
        return None

    def link(text: str, number: int) -> Markup:
        if not 1 <= number <= page.pages:
            return element("span", text)
        return element("a", text, href=list_url(filters, number))

    return element(
        "nav",
        link("Newer", page.number - 1),
        element("span", f"Page {page.number} of {page.pages}"),
        link("Older", page.number + 1),
        class_="pager",
        aria_label="Pages",
    )


def _table(heads: Sequence[str], rows: Iterable[Row]) -> Markup:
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


def _document(title: str, current: View | None, *content: Child) -> str:
    """`title` is saved in the browser history, so never put stored text in it."""
    links = [
        element("a", name, href=f"/{view}", aria_current="page" if view is current else None)
        for view, name in TITLES.items()
    ]
    head = element(
        "head",
        element("meta", charset="utf-8"),
        element("meta", name="viewport", content="width=device-width, initial-scale=1"),
        # A browser that offers to translate a page sends its text to a cloud service.
        element("meta", name="google", content="notranslate"),
        element("title", f"{title} · local-harness"),
        element("link", rel="stylesheet", href="/style.css"),
    )
    body = element(
        "body",
        element("header", element("strong", "local-harness"), element("nav", *links)),
        element("main", *content),
    )
    return "<!doctype html>\n" + element("html", head, body, lang="en", translate="no")
