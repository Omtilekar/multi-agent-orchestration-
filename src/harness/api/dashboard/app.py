"""Decides what to answer to each request. Knows nothing about sockets, so tests can call it directly."""

from __future__ import annotations

import logging
import secrets
import sqlite3
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qsl, unquote, urlsplit

from harness.api.dashboard import pages
from harness.api.dashboard.demo import Demo
from harness.api.dashboard.layout import Shell, View
from harness.api.dashboard.overview import overview_page
from harness.api.dashboard.pages import Filters
from harness.core.traces import to_otlp
from harness.storage import Database, HistoryRepository, Search

logger = logging.getLogger(__name__)

MAX_SEARCHES = 500
_STATIC = Path(__file__).with_name("static")
FILES = {
    name: (content_type, (_STATIC / name).read_bytes())
    for name, content_type in {
        "style.css": "text/css; charset=utf-8",
        "inter.woff2": "font/woff2",
        "space-grotesk.woff2": "font/woff2",
    }.items()
}
"""Read at the start, so that no address can name another file."""


@dataclass(frozen=True)
class Response:
    status: int
    body: str | bytes = ""
    content_type: str = "text/html; charset=utf-8"
    location: str | None = None
    save_as: str | None = None
    """The browser saves it as a file with this name instead of showing it."""


class Dashboard:
    max_form_bytes = 4096

    def __init__(
        self, database: Database, demo: Demo | None = None, shell: Shell | None = None
    ) -> None:
        """`shell` is the frame of another app that these pages are a part of."""
        self._demo = demo
        self.shell = shell or Shell(demo=demo is not None)
        self._history = HistoryRepository(database)
        self._searches = _Searches()
        # One page at a time: a running harness gives up on a write if reads keep it waiting.
        self._reading = Lock()

    def get(self, target: str) -> Response:
        """`target` is the path and query, as the browser sends them."""
        return self.read(lambda: self._get(target))

    def read(self, page: Callable[[], Response]) -> Response:
        """Makes a page from the records, or one that says why that failed."""
        try:
            with self._reading:
                return page()
        except sqlite3.OperationalError as error:
            logger.warning("dashboard could not read the database: %s", type(error).__name__)
            text = "The database is busy or cannot be read. Reload the page in a few seconds."
            return Response(503, self.shell.message("Try again", text))
        except Exception as error:  # the message could quote an email
            logger.error("dashboard page failed: %s", type(error).__name__)
            text = f"This page could not be made: {type(error).__name__}."
            return Response(500, self.shell.message("Something went wrong", text))

    def takes(self, target: str) -> bool:
        return target in ("/search", "/play")

    def post(self, target: str, form: Mapping[str, str]) -> Response:
        return self.play() if target == "/play" else self.search(form)

    def message(self, title: str, text: str) -> str:
        return self.shell.message(title, text)

    def search(self, form: Mapping[str, str]) -> Response:
        """Turns the search form into the address of the list, so that Back and Reload work."""
        if form.get("view") not in set(View):
            return self._not_found()
        words = form.get("words", "").strip()[: pages.MAX_WORDS_CHARS]
        search_id = self._searches.keep(words) if words else None
        filters = _filters(View(form["view"]), form, words, search_id)
        return Response(303, location=self.shell.url(pages.list_url(filters)))

    def play(self) -> Response:
        if self._demo is None:
            return self._not_found()
        return Response(303, location=self.shell.url(f"/runs/{self._demo.play()}"))

    def _not_found(self) -> Response:
        return Response(404, self.shell.message("Not found", "There is no such page."))

    def _get(self, target: str) -> Response:
        parts = urlsplit(target)
        query = dict(parse_qsl(parts.query))
        match parts.path.split("/")[1:]:
            case [""]:
                first = datetime.now().astimezone().date() - timedelta(days=6)  # the first column
                since = datetime.combine(first, time()).astimezone()
                return Response(200, overview_page(self.shell, self._history.totals(since)))
            case [name] if name in FILES:
                content_type, content = FILES[name]
                return Response(200, content, content_type)
            case [View.RUNS, run_id] if run_id:
                return self._run(unquote(run_id))
            case [View.RUNS, run_id, "trace.json"] if run_id:
                return self._trace(unquote(run_id))
            case [name] if name in set(View):
                return self._list(View(name), query)
        return self._not_found()

    def _list(self, view: View, query: Mapping[str, str]) -> Response:
        search_id = query.get("search")
        words = self._searches.find(search_id) if search_id else ""
        if words is None:  # showing everything instead would look like a result
            text = "This search is no longer kept. Please search again."
            return Response(404, self.shell.message("Search again", text))
        filters = _filters(view, query, words, search_id)
        since = None
        if filters.period != "all":
            since = datetime.now(UTC) - timedelta(days=int(filters.period))
        search = Search(words=words, since=since, status=filters.status)
        number = _page_number(query.get("page", ""))
        match view:
            case View.RUNS:
                body = pages.runs_page(self.shell, filters, self._history.runs(search, number))
            case View.TASKS:
                body = pages.tasks_page(self.shell, filters, self._history.tasks(search, number))
            case View.CALLS:
                body = pages.calls_page(self.shell, filters, self._history.calls(search, number))
            case View.FLAGS:
                body = pages.flags_page(self.shell, filters, self._history.flags(search, number))
        return Response(200, body)

    def _run(self, run_id: str) -> Response:
        run = self._history.run(run_id)
        if run is None:
            text = "This run does not exist, or it was deleted because it was too old."
            return Response(404, self.shell.message("Run not found", text))
        history = self._history
        body = pages.run_page(
            self.shell,
            run,
            history.run_tasks(run_id),
            history.run_calls(run_id),
            history.run_flags(run_id),
            history.run_spans(run_id),
        )
        return Response(200, body)

    def _trace(self, run_id: str) -> Response:
        spans = self._history.run_spans(run_id)
        if not spans:
            text = "Nothing was traced in this run, or it was deleted because it was too old."
            return Response(404, self.shell.message("No trace", text))
        return Response(200, to_otlp(run_id, spans), "application/json", save_as="trace.json")


class _Searches:
    """Search words by ID, in memory only."""

    def __init__(self) -> None:
        self._words: OrderedDict[str, str] = OrderedDict()
        self._lock = Lock()  # each request has its own thread

    def keep(self, words: str) -> str:
        search_id = secrets.token_hex(4)
        with self._lock:
            self._words[search_id] = words
            if len(self._words) > MAX_SEARCHES:
                self._words.popitem(last=False)
        return search_id

    def find(self, search_id: str) -> str | None:
        with self._lock:
            return self._words.get(search_id)


def _filters(view: View, values: Mapping[str, str], words: str, search_id: str | None) -> Filters:
    """Unknown values become the default, which the form then shows."""
    period, status = values.get("period", ""), values.get("status")
    return Filters(
        view=view,
        words=words,
        search_id=search_id,
        period=period if period in pages.PERIODS else pages.DEFAULT_PERIOD,
        status=status if status in pages.STATUSES[view] else None,
    )


def _page_number(text: str) -> int:
    return int(text) if text.isascii() and text.isdigit() and len(text) < 9 else 1
