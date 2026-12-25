"""The GitHub connector on made-up answers of the GitHub API. Nothing here reaches the network."""

from __future__ import annotations

import io
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.message import Message
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request
from uuid import uuid4

import pytest

from harness.connectors.github import NEW_TOKEN_URL, RealGitHub, WindowsTokenStore, api, log_in
from harness.connectors.github.api import (
    GitHubBusyError,
    GitHubRefusedError,
    GitHubSignInNeededError,
    GitHubUnreachableError,
)
from harness.connectors.github.auth import TokenRefusedError, TokenStoreError

NOW = datetime(2027, 3, 9, 7, 0, tzinfo=UTC)
SINCE = NOW - timedelta(days=1)
TOKEN = "github_pat_madeup"  # noqa: S105


class MemoryStore:
    def __init__(self, token: str | None = TOKEN) -> None:
        self.token = token

    def load(self) -> str | None:
        return self.token

    def save(self, token: str) -> None:
        self.token = token

    def delete(self) -> None:
        self.token = None


def issue(number: int, *, pr: bool = False, merged: bool = False, **changes: Any) -> dict[str, Any]:
    old = "2027-01-01T00:00:00Z"
    page = "pull" if pr else "issues"
    values = {
        "html_url": f"https://github.com/sam/app/{page}/{number}",
        "number": number,
        "title": f"Thread {number}",
        "state": "open",
        "user": {"login": "ada"},
        "created_at": old,
        "updated_at": "2027-03-08T12:00:00Z",
        "closed_at": None,
        "unknown_field": 1,
    }
    if pr:
        values["pull_request"] = {"merged_at": changes.get("closed_at") if merged else None}
    return {**values, **changes}


def run(conclusion: str, hour: int, workflow: int = 1, branch: str = "main") -> dict[str, Any]:
    at = f"2027-03-08T{hour:02}:00:00Z"
    return {
        "name": f"CI {workflow}",
        "workflow_id": workflow,
        "head_branch": branch,
        "conclusion": conclusion,
        "html_url": f"https://github.com/sam/app/actions/runs/{hour}",
        "created_at": at,
        "updated_at": at,
    }


class StubGitHub:
    """Answers a search by the first of its `searches` whose words are all in the query."""

    def __init__(self) -> None:
        self.searches: dict[str, list[dict[str, Any]]] = {}
        self.runs: list[dict[str, Any]] = []
        self.repos = [{"full_name": "sam/app", "pushed_at": "2027-03-08T12:00:00Z"}]
        self.errors: dict[str, Exception] = {}
        self.requests: list[Request] = []

    def __call__(self, request: Request) -> bytes:
        self.requests.append(request)
        url = urlsplit(request.full_url)
        for part, error in self.errors.items():
            if part in url.path:
                raise error
        if url.path == "/user":
            return b'{"login": "sam"}'
        if url.path == "/user/repos":
            return json.dumps(self.repos).encode()
        if url.path.endswith("/actions/runs"):
            return json.dumps({"total_count": len(self.runs), "workflow_runs": self.runs}).encode()
        query = parse_qs(url.query)["q"][0].split()
        for words, items in self.searches.items():
            if set(words.split()) <= set(query):
                return json.dumps({"total_count": len(items), "items": items}).encode()
        return b'{"total_count": 0, "incomplete_results": false, "items": []}'

    def read(self) -> Any:
        return RealGitHub(MemoryStore(), self).read_updates(SINCE, NOW)


def test_each_thread_is_only_in_the_first_list_that_it_fits() -> None:
    closed = "2027-03-08T20:00:00Z"
    today = "2027-03-08T18:00:00Z"
    github = StubGitHub()
    to_review = issue(1, pr=True)
    github.searches = {
        "is:pr review-requested:sam": [to_review],
        "is:issue assignee:sam": [issue(2, updated_at="2026-01-01T00:00:00Z")],
        "is:pr user:sam": [
            to_review,
            issue(3, pr=True, merged=True, state="closed", created_at=today, closed_at=closed),
            issue(4, pr=True, draft=True, created_at=today),
        ],
        "is:issue user:sam": [issue(5), issue(6, state="closed", closed_at=closed)],
        "is:issue involves:sam": [issue(5), issue(7, user=None)],
        "is:pr author:sam": [issue(4, pr=True), issue(8, pr=True)],
    }
    update = github.read()

    def numbers(threads: list[Any]) -> list[int]:
        return sorted(thread.number for thread in threads)

    assert numbers(update.to_review) == [1]
    assert numbers(update.assigned) == [2]
    assert numbers(update.finished) == [3, 6]
    assert numbers(update.new) == [4]
    assert numbers(update.active) == [5, 7]
    assert numbers(update.still_open) == [8]
    assert update.problems == []
    states = {thread.number: thread.state for thread in [*update.finished, *update.new]}
    assert states == {3: "merged", 4: "draft", 6: "closed"}
    assert update.to_review[0].repo == "sam/app"
    assert {thread.author for thread in update.active} == {"ada", "ghost"}


def test_searches_ask_only_for_what_changed() -> None:
    github = StubGitHub()
    github.read()
    searches = [
        parse_qs(urlsplit(request.full_url).query)["q"][0]
        for request in github.requests
        if "/search/" in request.full_url
    ]
    for query in searches:
        assert ("is:pr" in query) != ("is:issue" in query)  # GitHub refuses a mixed search
        assert "is:open" in query or "updated:>=2027-03-08T07:00:00Z" in query


def test_only_the_newest_run_of_a_workflow_and_branch_counts() -> None:
    github = StubGitHub()
    github.runs = [
        run("success", 12),
        run("failure", 10),  # repaired at 12
        run("failure", 11, workflow=2),
        run("success", 9, workflow=2),
        run("timed_out", 8, branch="idea"),
        run("cancelled", 7, workflow=3),
    ]
    failed = github.read().failed_runs
    assert [(item.workflow, item.branch) for item in failed] == [("CI 2", "main"), ("CI 1", "idea")]


def test_a_run_that_began_before_the_last_update_and_failed_after_it_counts() -> None:
    github = StubGitHub()
    late = {**run("failure", 6), "updated_at": "2027-03-08T07:05:00Z"}
    known = run("failure", 5, workflow=2)  # over before the last update
    github.runs = [late, known]
    assert [item.workflow for item in github.read().failed_runs] == ["CI 1"]


def test_checks_are_read_only_where_work_goes_on() -> None:
    github = StubGitHub()
    fresh = {"pushed_at": "2027-03-08T12:00:00Z"}
    github.repos = [
        *({"full_name": f"sam/app{number}", **fresh} for number in range(25)),
        {"full_name": "sam/old", "pushed_at": "2026-01-01T00:00:00Z"},
        {"full_name": "sam/archived", "archived": True, **fresh},
        {"full_name": "sam/empty", "pushed_at": None},
    ]
    problems = github.read().problems
    paths = [urlsplit(request.full_url).path for request in github.requests]
    assert sum(path.endswith("/actions/runs") for path in paths) == 20
    assert problems == ["Checks were read for the 20 last used of 25 repositories"]


def test_a_part_that_fails_is_named_and_the_rest_counts() -> None:
    github = StubGitHub()
    github.searches = {"is:issue user:sam": [issue(5)]}
    github.errors = {"/actions/": GitHubRefusedError(403)}
    update = github.read()
    assert [thread.number for thread in update.active] == [5]
    assert len(update.problems) == 1
    assert "the checks of sam/app" in update.problems[0]
    assert "HTTP 403" in update.problems[0]
    assert not update.try_again  # a missing permission would fail every day
    github.errors = {"/actions/": GitHubBusyError()}
    assert github.read().try_again


def test_an_answer_with_another_shape_is_a_problem_without_its_text() -> None:
    github = StubGitHub()
    github.searches = {"is:issue user:sam": [{"title": "private words"}]}
    problems = github.read().problems
    assert len(problems) == 1
    assert "private words" not in problems[0]


def test_more_matches_than_one_page_are_mentioned() -> None:
    def many(request: Request) -> bytes:
        if "/search/" in request.full_url:
            return json.dumps({"total_count": 140, "items": [issue(1)]}).encode()
        return StubGitHub()(request)

    update = RealGitHub(MemoryStore(), many).read_updates(SINCE, NOW)
    assert "Only 1 of 140 review requests were read" in update.problems


@pytest.mark.parametrize("error", [GitHubSignInNeededError(), GitHubUnreachableError()])
def test_no_token_and_no_internet_end_the_update(error: Exception) -> None:
    github = StubGitHub()
    github.errors = {"/search/": error}
    with pytest.raises(type(error)):
        github.read()


def test_a_missing_token_is_explained_without_a_request() -> None:
    github = StubGitHub()
    with pytest.raises(GitHubSignInNeededError, match="--github-login"):
        RealGitHub(MemoryStore(None), github).read_updates(SINCE, NOW)
    assert github.requests == []


def test_the_form_for_a_token_asks_only_to_read() -> None:
    fields = parse_qs(urlsplit(NEW_TOKEN_URL).query)
    assert set(fields) - {"name", "description", "expires_in"} == {
        "actions",
        "issues",
        "pull_requests",
    }
    assert {fields[name][0] for name in ("actions", "issues", "pull_requests")} == {"read"}


def test_a_token_is_tried_before_it_is_kept() -> None:
    store = MemoryStore(None)
    github = StubGitHub()
    assert log_in(TOKEN, store, github) == "sam"
    assert store.token == TOKEN
    assert github.requests[0].get_header("Authorization") == f"Bearer {TOKEN}"

    refused = MemoryStore(None)
    github.errors = {"/user": GitHubSignInNeededError()}
    with pytest.raises(GitHubSignInNeededError):
        log_in(TOKEN, refused, github)
    assert refused.token is None


@pytest.mark.parametrize("token", ["ghp_classic", "gho_app", "", "github_pat_a\nX-Header: b"])
def test_tokens_that_could_write_are_refused(token: str) -> None:
    store = MemoryStore(None)
    github = StubGitHub()
    with pytest.raises(TokenRefusedError):
        log_in(token, store, github)
    assert store.token is None
    assert github.requests == []


@pytest.mark.parametrize(
    ("url", "method"),
    [
        ("https://api.github.com/user", "POST"),
        ("https://api.github.com/user", "DELETE"),
        ("https://api.github.com.example/user", "GET"),
        ("http://api.github.com/user", "GET"),
    ],
)
def test_only_reading_from_github_is_possible(url: str, method: str) -> None:
    with pytest.raises(ValueError, match="may send"):
        api.send(Request(url, method=method))  # noqa: S310


def http_error(code: int, headers: dict[str, str] | None = None) -> HTTPError:
    message = Message()
    for name, value in (headers or {}).items():
        message[name] = value
    return HTTPError("https://api.github.com/x?q=secret", code, "secret", message, io.BytesIO())


@pytest.mark.parametrize(
    ("make", "expected", "tries"),
    [
        (lambda: http_error(401), GitHubSignInNeededError, 1),
        (lambda: http_error(403), GitHubRefusedError, 1),
        (lambda: http_error(302), GitHubRefusedError, 1),
        (lambda: http_error(403, {"x-ratelimit-remaining": "0"}), GitHubBusyError, 3),
        (lambda: http_error(502), GitHubBusyError, 3),
        (lambda: URLError("no dns"), GitHubUnreachableError, 1),
    ],
)
def test_failures_are_told_apart_without_quoting(
    make: Callable[[], Exception],
    expected: type[Exception],
    tries: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    class Opener:
        def open(self, request: Request, timeout: float) -> None:
            calls.append(request)
            raise make()

    monkeypatch.setattr(api, "_opener", Opener())
    monkeypatch.setattr(api.time, "sleep", lambda _: None)
    with pytest.raises(expected) as caught:
        api.send(Request("https://api.github.com/x?q=secret"))
    assert len(calls) == tries
    assert "secret" not in str(caught.value)
    assert caught.value.__context__ is None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager")
def test_windows_keeps_the_token() -> None:
    store = WindowsTokenStore(f"local-harness/test-{uuid4().hex}")
    try:
        assert store.load() is None
        store.save(TOKEN)
        assert store.load() == TOKEN
    finally:
        store.delete()
    assert store.load() is None


@pytest.mark.skipif(sys.platform == "win32", reason="other systems have no store yet")
def test_other_systems_are_told_so() -> None:
    with pytest.raises(TokenStoreError, match="Windows only"):
        WindowsTokenStore().load()
