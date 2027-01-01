"""The dashboard over HTTP: who gets in, what the pages show, and that stored text stays text."""

from __future__ import annotations

import http.client
import ipaddress
import logging
import re
import socket
import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import pytest
from history_data import MadeUpHistory

from harness import cli
from harness.api.dashboard import DashboardServer, server
from harness.api.dashboard.app import MAX_SEARCHES, Dashboard
from harness.api.dashboard.demo import SHOWCASE, Demo
from harness.api.dashboard.project import AUTHOR, GITHUB_URL, PARTS, RESULTS, ROADMAP
from harness.schemas import RunStatus, TaskStatus, ToolCallStatus
from harness.storage import Database, HistoryRepository, Search

ROOT = Path(__file__).resolve().parents[2]

LISTS = ["/runs", "/tasks", "/calls", "/flags"]
HOSTILE = (
    '</title></code><script>alert(1)</script><img src="https://evil.example/x">'
    '<a href=\'https://evil.example\'>" onclick="x" [link](https://evil.example)\u202e\x1b[2J'
)


@pytest.fixture
def made_up(tmp_path: Path) -> MadeUpHistory:
    return MadeUpHistory(tmp_path / "harness.db")


@pytest.fixture
def running(made_up: MadeUpHistory) -> Iterator[DashboardServer]:
    with DashboardServer(made_up.database) as dashboard:
        threading.Thread(target=dashboard.serve_forever, args=(0.01,), daemon=True).start()
        yield dashboard
        dashboard.shutdown()


class Browser:
    """Sends the cookie like a browser that opened the link."""

    def __init__(self, dashboard: DashboardServer) -> None:
        self.address, self.port = dashboard.server_name, dashboard.server_port
        self.headers = {"Cookie": f"{dashboard.cookie}={dashboard.key}"}

    def send(
        self, method: str, path: str, form: dict[str, str] | None = None, **headers: str
    ) -> tuple[http.client.HTTPResponse, str]:
        connection = http.client.HTTPConnection(self.address, self.port, timeout=5)
        body = urlencode(form) if form is not None else None
        connection.request(method, path, body, {**self.headers, **headers})
        response = connection.getresponse()
        text = response.read().decode()
        connection.close()
        return response, text

    def get(self, path: str) -> str:
        response, text = self.send("GET", path)
        assert response.status == 200, text
        return text

    def search(self, view: str, words: str, **form: str) -> str:
        response, _ = self.send("POST", "/search", {"view": view, "words": words, **form})
        assert response.status == 303
        return response.headers["Location"]


@pytest.fixture
def browser(running: DashboardServer) -> Browser:
    return Browser(running)


def test_the_printed_link_lets_a_browser_in(running: DashboardServer, browser: Browser) -> None:
    browser.headers = {}
    response, _ = browser.send("GET", urlsplit(running.url).path)
    assert (response.status, response.headers["Location"]) == (303, "/")
    cookie = response.headers["Set-Cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=Strict" in cookie
    browser.headers = {"Cookie": cookie.split(";")[0]}
    assert "Nothing found" in browser.get("/runs")


@pytest.mark.parametrize(
    "path", [*LISTS, "/", "/runs/r", "/style.css", "/inter.woff2", "/open/wrong", "/open/é"]
)
@pytest.mark.parametrize("cookie", [None, "harness_1=x", "wrong", ";;=\x7f"])
def test_nothing_is_shown_without_the_key(
    made_up: MadeUpHistory,
    running: DashboardServer,
    browser: Browser,
    path: str,
    cookie: str | None,
) -> None:
    made_up.task("r", datetime.now(UTC), "goal-fixture-51aa")
    wrong = f"{running.cookie}=wrong" if cookie == "wrong" else cookie
    browser.headers = {"Cookie": wrong} if wrong else {}
    response, text = browser.send("GET", path.replace("é", "%C3%A9"))
    assert response.status == 403
    assert "fixture" not in text
    assert running.key not in text
    for action in ("/search", "/play"):
        assert browser.send("POST", action, {"view": "runs"})[0].status == 403


def test_a_refused_form_is_read_to_its_end(running: DashboardServer) -> None:
    """Closing a connection with unread text in it resets it, and Windows can then lose the answer."""
    head = f"POST /search HTTP/1.1\r\nHost: {running.host}\r\nContent-Length: 30000\r\n\r\n"
    with socket.create_connection((running.server_name, running.server_port), 10) as connection:
        connection.sendall(head.encode() + bytes(30000))
        time.sleep(0.3)  # until the server has answered and closed
        answer = b""
        while part := connection.recv(65536):
            answer += part
    assert b" 403 " in answer.splitlines()[0]


def test_another_host_name_is_refused(running: DashboardServer, browser: Browser) -> None:
    for host in ("evil.example", f"evil.example:{browser.port}", f"localhost:{browser.port}", ""):
        assert browser.send("GET", "/runs", Host=host)[0].status == 403
        assert browser.send("GET", urlsplit(running.url).path, Host=host)[0].status == 403


def test_only_this_pc_can_connect(running: DashboardServer) -> None:
    assert ipaddress.ip_address(str(running.server_address[0])).is_loopback


def test_the_cookie_is_not_sent_to_other_local_programs(
    made_up: MadeUpHistory, running: DashboardServer
) -> None:
    """Browsers send it to every port of the address, and other programs use 127.0.0.1."""
    with DashboardServer(made_up.database) as other:
        assert len({running.server_name, other.server_name, "127.0.0.1"}) == 3


def test_odd_cookies_of_other_programs_do_no_harm(browser: Browser) -> None:
    key = browser.headers["Cookie"]
    for cookies in (f'prefs={{"a":1}}; {key}', f"a=b c; {key}", f"{key}; a=b c", f"x;;{key}"):
        browser.headers = {"Cookie": cookies}
        browser.get("/runs")


def test_two_dashboards_have_their_own_key_and_port(
    made_up: MadeUpHistory, running: DashboardServer
) -> None:
    with DashboardServer(made_up.database) as other:
        assert other.key != running.key
        assert other.cookie != running.cookie


@pytest.mark.parametrize("method", ["PUT", "DELETE", "PATCH", "OPTIONS"])
def test_other_methods_are_refused(browser: Browser, method: str) -> None:
    assert browser.send(method, "/runs")[0].status == 501


@pytest.mark.parametrize(
    ("path", "length", "status"),
    [("/runs", "5", 400), ("/search", "x", 400), ("/search", "-1", 400), ("/search", "9999", 413)],
)
def test_odd_forms_are_refused(browser: Browser, path: str, length: str, status: int) -> None:
    assert browser.send("POST", path, **{"Content-Length": length})[0].status == status


class _Parsed(HTMLParser):
    def __init__(self, text: str) -> None:
        super().__init__()
        self.tags: set[str] = set()
        self.links: list[str] = []
        self.attributes: set[str] = set()
        self.feed(text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.add(tag)
        self.attributes |= {name for name, _ in attrs}
        self.links += [value or "" for name, value in attrs if name in {"href", "src", "action"}]


def test_stored_text_cannot_add_markup_links_or_pictures(
    made_up: MadeUpHistory, browser: Browser
) -> None:
    now = datetime.now(UTC)
    made_up.task("r", now, HOSTILE, agent=HOSTILE)
    made_up.tool("r", now, args=HOSTILE, tool=HOSTILE, error_type=HOSTILE)
    made_up.briefing("r", now, HOSTILE, HOSTILE)
    made_up.flag("r", now)
    made_up.tool("../<x>", now)
    searched = [browser.search(path[1:], "<script>") for path in LISTS]
    for path in ["/", *LISTS, *searched, "/runs/r"]:
        text = browser.get(path)
        page = _Parsed(text)
        assert not page.tags & {"script", "img", "iframe", "style"}
        assert not {name for name in page.attributes if name.startswith("on")}
        links = [link for link in page.links if link[0] != "#" and link != GITHUB_URL]
        assert all(link.startswith("/") and link[1:2] != "/" for link in links), path
        assert ("&lt;script&gt;" in text) is (path != "/")  # the overview shows no stored text
        assert "\u202e" not in text
        assert "\x1b" not in text
    assert "/runs/..%2F%3Cx%3E" in _Parsed(browser.get("/runs")).links
    assert "../&lt;x&gt;" in browser.get("/runs/..%2F%3Cx%3E")


def test_every_answer_forbids_scripts_other_sites_and_copies(browser: Browser) -> None:
    for path in ("/runs", "/style.css", "/nothing"):
        headers = browser.send("GET", path)[0].headers
        policy = headers["Content-Security-Policy"]
        assert policy.startswith("default-src 'none'; style-src 'self';")
        assert "script" not in policy
        assert headers["Cache-Control"] == "no-store"
        assert headers["X-Content-Type-Options"] == "nosniff"
    fonts = re.findall(r"url\((.*?)\)", browser.get("/style.css"))
    assert fonts == ['"/inter.woff2"', '"/space-grotesk.woff2"']
    assert "@import" not in browser.get("/style.css")


def test_page_titles_hold_no_stored_text(made_up: MadeUpHistory, browser: Browser) -> None:
    made_up.task("r", datetime.now(UTC), "goal-fixture-51aa")
    title = re.search("<title>(.*?)</title>", browser.get("/runs/r"))
    assert title is not None
    assert title[1] == "Run · local-harness"


def test_search_words_stay_out_of_the_address(made_up: MadeUpHistory, browser: Browser) -> None:
    now = datetime.now(UTC)
    made_up.task("one", now, "Did the school write?")
    made_up.task("two", now, "Anything urgent?")
    address = browser.search("runs", "  school ", period="30", status="done")
    assert "school" not in address
    text = browser.get(address)
    assert "Did the school write?" in text
    assert "Anything urgent?" not in text
    assert "1 found" in text
    assert 'value="school"' in text
    assert 'value="30" selected' in text


def test_a_search_that_is_gone_does_not_show_everything(made_up: MadeUpHistory) -> None:
    dashboard = Dashboard(made_up.database)
    first = dashboard.search({"view": "runs", "words": "x"}).location
    assert first is not None
    assert dashboard.get(first).status == 200
    for _ in range(MAX_SEARCHES):
        dashboard.search({"view": "runs", "words": "x"})
    assert dashboard.get(first).status == 404


@pytest.mark.parametrize("path", LISTS)
def test_a_week_is_shown_unless_another_period_is_chosen(
    made_up: MadeUpHistory, browser: Browser, path: str
) -> None:
    for days in (6, 20, 40):
        moment = datetime.now(UTC) - timedelta(days=days)
        made_up.task(f"run-{days}", moment)
        made_up.tool(f"run-{days}", moment)
        made_up.flag(f"run-{days}", moment)
    for query, count in (("", 1), ("?period=30", 2), ("?period=all", 3), ("?period=x&page=x", 1)):
        assert f"{count} found" in browser.get(path + query)


def test_pages_keep_the_filters(made_up: MadeUpHistory, browser: Browser) -> None:
    for _ in range(51):
        made_up.task("r", datetime.now(UTC), "school", TaskStatus.PARTIAL)
    address = browser.search("tasks", "school", period="all", status="partial")
    older = next(link for link in _Parsed(browser.get(address)).links if "page=2" in link)
    text = browser.get(older)
    assert "Page 2 of 2" in text
    assert "51 found" in text
    assert older.startswith(address)


def test_a_crashed_run_is_not_shown_as_running(made_up: MadeUpHistory, browser: Browser) -> None:
    made_up.task("r", datetime.now(UTC) - timedelta(hours=3), status=TaskStatus.RUNNING)
    made_up.task("new", datetime.now(UTC), status=TaskStatus.RUNNING)
    for path in ("/runs", "/runs/r", "/tasks"):
        assert "</span>unfinished</span>" in browser.get(path)
    for path in ("/runs", "/tasks"):
        assert "1 found" in browser.get(f"{path}?status=unfinished")
        assert "1 found" in browser.get(f"{path}?status=running")


def test_a_busy_browser_does_not_block_the_harness(
    made_up: MadeUpHistory, browser: Browser
) -> None:
    for _ in range(300):
        made_up.tool("r", datetime.now(UTC))
    stop = threading.Event()

    def reload() -> None:
        while not stop.is_set():
            browser.get("/runs")

    tabs = [threading.Thread(target=reload, daemon=True) for _ in range(8)]
    for tab in tabs:
        tab.start()
    try:
        for _ in range(20):
            made_up.tool("written", datetime.now(UTC))  # raises if it has to wait too long
    finally:
        stop.set()
        for tab in tabs:
            tab.join()
    assert "All 20 tool and model calls" in browser.get("/runs/written")


def test_unknown_pages_are_explained(browser: Browser) -> None:
    for path in ("/nothing", "/runs/none", "/runs/", "/runs/a/b", "//evil.example/runs", "/%00"):
        response, text = browser.send("GET", path)
        assert response.status == 404, path
        assert "ot found" in text


def test_a_failing_page_leaks_nothing(
    made_up: MadeUpHistory,
    browser: Browser,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    made_up.task("r", datetime.now(UTC), "goal-fixture-51aa")
    with made_up.database.transaction() as connection:
        connection.execute("UPDATE tasks SET status = 'status-fixture-90fe'")
    with caplog.at_level(logging.DEBUG):
        response, text = browser.send("GET", "/tasks")
    assert response.status == 500
    captured = capfd.readouterr()
    assert "fixture" not in text + caplog.text + captured.out + captured.err


def test_requests_are_not_logged(
    made_up: MadeUpHistory,
    browser: Browser,
    caplog: pytest.LogCaptureFixture,
    capfd: pytest.CaptureFixture[str],
) -> None:
    with caplog.at_level(logging.DEBUG):
        browser.get(browser.search("runs", "words-fixture-3c"))
    captured = capfd.readouterr()
    assert not captured.out + captured.err + caplog.text


def test_the_command_opens_the_dashboard_and_stops_on_ctrl_c(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    opened: list[str] = []
    deleted: list[int] = []

    def ctrl_c(self: DashboardServer) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.delenv("HARNESS_MODEL", raising=False)  # reading needs no model
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli, "delete_old_records", lambda database, days: deleted.append(days))
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    monkeypatch.setattr(server.DashboardServer, "serve_forever", ctrl_c)
    assert cli.main(["--dashboard"]) == 0
    out = capsys.readouterr().out
    assert opened[0] in out
    assert "Dashboard closed." in out
    assert deleted
    with pytest.raises(SystemExit):
        cli.main(["--dashboard", "What?"])


def test_the_made_up_dashboard_never_opens_the_real_database(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def ctrl_c(self: DashboardServer) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: None)
    monkeypatch.setattr(server.DashboardServer, "serve_forever", ctrl_c)
    assert cli.main(["--dashboard", "--fake"]) == 0
    assert "made up" in capsys.readouterr().out
    assert not (tmp_path / "harness.db").exists()
    assert HistoryRepository(Database(tmp_path / "demo.db")).runs(Search()).total > 20


def test_sample_runs_never_replace_real_ones(made_up: MadeUpHistory) -> None:
    with pytest.raises(ValueError, match=r"demo\.db"):
        Demo(made_up.database)


@pytest.fixture
def demo(tmp_path: Path) -> Iterator[DashboardServer]:
    database = Database(tmp_path / "demo.db")
    samples = Demo(database)
    samples.fill()
    with DashboardServer(database, samples) as dashboard:
        threading.Thread(target=dashboard.serve_forever, args=(0.01,), daemon=True).start()
        yield dashboard
        dashboard.shutdown()


def test_sample_runs_fill_every_page(demo: DashboardServer, tmp_path: Path) -> None:
    browser = Browser(demo)
    for path in ("/", *LISTS):
        text = browser.get(path)
        assert "Made-up data" in text
        assert "Play a sample run" in text
        assert "Nothing found" not in text
    history = HistoryRepository(Database(tmp_path / "demo.db"))
    before = history.runs(Search()).total
    assert {run.status for run in history.runs(Search()).entries} == {
        RunStatus.DONE,
        RunStatus.PARTIAL,
        RunStatus.FAILED,
    }
    Demo(Database(tmp_path / "demo.db")).fill()
    assert history.runs(Search()).total == before


def test_a_sample_run_plays_live_and_only_once_at_a_time(
    demo: DashboardServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    waiting = threading.Event()
    monkeypatch.setattr("harness.api.dashboard.pages._SETTLED", timedelta(0))
    monkeypatch.setattr("harness.api.dashboard.demo._Live.wait", lambda self, s: waiting.wait(5))
    browser = Browser(demo)
    try:
        response, _ = browser.send("POST", "/play")
        assert response.status == 303
        address = response.headers["Location"]
        text = browser.get(address)
        assert SHOWCASE.question in text
        assert 'http-equiv="refresh"' in text
        assert browser.send("POST", "/play")[0].headers["Location"] == address
    finally:
        waiting.set()
    for _ in range(200):
        text = browser.get(address)
        # Without the settling time, the page can also look finished between two steps of the run.
        if 'http-equiv="refresh"' not in text and "All 10 tool and model calls" in text:
            break
        time.sleep(0.02)
    assert 'http-equiv="refresh"' not in text
    assert "Replay" in text
    assert "All 10 tool and model calls" in text


def test_real_runs_have_no_sample_button(made_up: MadeUpHistory, browser: Browser) -> None:
    made_up.task("r", datetime.now(UTC))
    for path in ("/", "/runs", "/runs/r"):
        text = browser.get(path)
        assert "Play a sample run" not in text
        assert "Made-up data" not in text
    assert browser.send("POST", "/play")[0].status == 404


def test_the_overview_shows_counts_and_the_project_but_no_stored_text(
    made_up: MadeUpHistory, browser: Browser
) -> None:
    now = datetime.now(UTC)
    for run in ("one", "two", "two"):
        made_up.task(run, now, "goal-fixture-51aa", TaskStatus.FAILED)
        made_up.tool(run, now, args="args-fixture-51aa")
        made_up.briefing(run, now, "sender-fixture-51aa", "subject-fixture-51aa")
        made_up.flag(run, now)
    text = browser.get("/")
    assert "fixture" not in text
    for number, name in ((2, "runs"), (3, "tool calls"), (0, "model calls")):
        assert f"<dt>{name}</dt><dd>{number}</dd>" in text
    page = _Parsed(text)
    assert GITHUB_URL in page.links
    assert f"Made by {AUTHOR}" in text
    assert {f"#{part.key}" for part in PARTS} <= set(page.links)
    assert all(f'id="{part.key}"' in text for part in PARTS)


def test_a_run_that_just_ended_reloads_once_more(made_up: MadeUpHistory, browser: Browser) -> None:
    """Between two agents, a run that goes on looks done."""
    made_up.task("new", datetime.now(UTC), seconds=0)
    made_up.task("old", datetime.now(UTC) - timedelta(minutes=1), seconds=0)
    assert 'http-equiv="refresh"' in browser.get("/runs/new")
    assert 'http-equiv="refresh"' not in browser.get("/runs/old")


def test_the_time_line_shows_failed_and_open_work(made_up: MadeUpHistory, browser: Browser) -> None:
    now = datetime.now(UTC)
    made_up.task("r", now, status=TaskStatus.RUNNING)
    made_up.tool("r", now, status=ToolCallStatus.ERROR, error_type="GmailBusyError")
    text = browser.get("/runs/r")
    assert "Email agent: running" in text
    assert 'class="task open"' in text
    assert "failed</title>" in text


def test_the_columns_add_up_to_the_runs(made_up: MadeUpHistory, browser: Browser) -> None:
    noon = datetime.now().astimezone().replace(hour=12)
    for days in range(9):
        made_up.task(f"run-{days}", (noon - timedelta(days=days)).astimezone(UTC))
    text = browser.get("/")
    assert "<dt>runs</dt><dd>7</dd>" in text
    assert text.count(": 1 runs, 0 failed") == 7


def test_the_overview_works_without_any_run(browser: Browser) -> None:
    assert "<dt>runs</dt><dd>0</dd>" in browser.get("/")


def test_the_overview_agrees_with_the_documents() -> None:
    roadmap = (ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    steps = re.findall(r"- \[(.)\] \*\*(M\d)", roadmap)
    ticked = {step: mark == "x" for mark, step in steps}
    assert {step: state == "Done" for step, _, state in ROADMAP} == ticked
    decisions = " ".join(
        path.read_text(encoding="utf-8") for path in (ROOT / "docs" / "decisions").glob("*.md")
    )
    for result in RESULTS:
        assert f"{result.right} of {result.total}" in decisions


def test_a_run_shows_its_trace_and_gives_it_as_a_file(demo: DashboardServer) -> None:
    browser = Browser(demo)
    runs = browser.search("runs", SHOWCASE.question)
    [address, *_] = re.findall(r'href="(/runs/\w+)"', browser.get(runs))
    text = browser.get(address)
    for shown in ("Where the time went", "Step by step", "By agent", "Turn 2", "search_emails"):
        assert shown in text
    assert f'href="{address}/trace.json"' in text
    response, file = browser.send("GET", f"{address}/trace.json")
    assert response.headers["Content-Disposition"] == 'attachment; filename="trace.json"'
    assert SHOWCASE.question not in file and "invoke_agent email" in file
    assert browser.send("GET", "/runs/none/trace.json")[0].status == 404


def test_a_run_from_before_there_were_traces_shows_its_tasks(
    made_up: MadeUpHistory, browser: Browser
) -> None:
    made_up.task("r", datetime.now(UTC) - timedelta(minutes=1))
    text = browser.get("/runs/r")
    assert "Step by step" in text and "Where the time went" not in text
