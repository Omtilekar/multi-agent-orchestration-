"""Collects the user's GitHub news. Code sorts it, so no model is needed and nothing is made up."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, ValidationError

from harness.connectors.github.api import (
    GitHubAnswerUnreadableError,
    GitHubBusyError,
    GitHubSignInNeededError,
    GitHubUnreachableError,
    Send,
    get,
    send,
)
from harness.connectors.github.auth import TokenStore, who_am_i
from harness.connectors.github.source import GitHubError
from harness.schemas import FailedRun, GitHubThread, GitHubUpdate, ThreadKind, ThreadState

PAGE = 100
"""The most that GitHub sends at once. Only the first page is read."""
MAX_REPOS = 20
_ACTIVE_DAYS = 30
_FAILED = {"failure", "timed_out", "startup_failure"}
_WEB = "https://github.com/"


class _Answer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)


class _Login(_Answer):
    login: str


class _Merge(_Answer):
    merged_at: AwareDatetime | None = None


class _Issue(_Answer):
    """GitHub also calls a pull request an issue."""

    html_url: str
    number: int
    title: str
    state: Literal["open", "closed"]
    user: _Login | None  # None for a deleted account
    draft: bool = False
    pull_request: _Merge | None = None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    closed_at: AwareDatetime | None = None

    def to_thread(self) -> GitHubThread:
        state = ThreadState(self.state)
        if self.pull_request and self.pull_request.merged_at:
            state = ThreadState.MERGED
        elif self.draft and state is ThreadState.OPEN:
            state = ThreadState.DRAFT
        return GitHubThread(
            kind=ThreadKind.PULL_REQUEST if self.pull_request else ThreadKind.ISSUE,
            repo="/".join(self.html_url.removeprefix(_WEB).split("/")[:2]),
            number=self.number,
            title=self.title,
            author=self.user.login if self.user else "ghost",
            state=state,
            url=self.html_url,
            created_at=self.created_at,
            updated_at=self.updated_at,
            closed_at=self.closed_at,
        )


class _Found(_Answer):
    total_count: int
    incomplete_results: bool = False
    items: list[_Issue]


class _Repo(_Answer):
    full_name: str
    archived: bool = False
    pushed_at: AwareDatetime | None = None


class _Repos(_Answer):
    repos: list[_Repo]


class _Run(_Answer):
    name: str | None = None
    workflow_id: int
    head_branch: str | None = None
    conclusion: str | None = None
    html_url: str
    created_at: AwareDatetime
    updated_at: AwareDatetime


class _Runs(_Answer):
    workflow_runs: list[_Run]


class RealGitHub:
    def __init__(self, store: TokenStore, send: Send = send) -> None:
        self._store = store
        self._send = send

    def read_updates(self, since: datetime, until: datetime) -> GitHubUpdate:
        token = self._store.load()
        if token is None:
            raise GitHubSignInNeededError
        return _Reader(token, self._send, since, until).read()


class _Reader:
    """Reads one update. A part that fails is named in `problems`, and the rest still counts."""

    def __init__(self, token: str, send: Send, since: datetime, until: datetime) -> None:
        self._token = token
        self._send = send
        self._since = since
        self._until = until
        self._problems: list[str] = []
        self._try_again = False

    def read(self) -> GitHubUpdate:
        me = who_am_i(self._token, self._send)
        changed = f"updated:>={_stamp(self._since)}"
        # GitHub wants issues and pull requests in separate searches.
        to_review = self._search("review requests", f"is:pr is:open review-requested:{me}")
        assigned = [
            *self._search("assigned pull requests", f"is:pr is:open assignee:{me}"),
            *self._search("assigned issues", f"is:issue is:open assignee:{me}"),
        ]
        news = [
            thread
            for kind, name in (("pr", "pull requests"), ("issue", "issues"))
            for whose, where in ((f"user:{me}", "your"), (f"involves:{me}", "followed"))
            for thread in self._search(f"{where} {name}", f"is:{kind} {whose} {changed}")
        ]
        mine = self._search("your open pull requests", f"is:pr is:open author:{me}")

        seen: set[str] = set()

        def take(
            threads: Iterable[GitHubThread], fits: Callable[[GitHubThread], bool] = lambda _: True
        ) -> list[GitHubThread]:
            """The fitting threads that no earlier list has, the last changed first."""
            taken = {t.url: t for t in threads if t.url not in seen and fits(t)}
            seen.update(taken)
            return sorted(taken.values(), key=lambda t: t.updated_at, reverse=True)

        return GitHubUpdate(
            login=me,
            since=self._since,
            until=self._until,
            to_review=take(to_review),
            assigned=take(assigned),
            failed_runs=self._failed_runs(),
            finished=take(news, lambda t: t.closed_at is not None and t.closed_at >= self._since),
            new=take(news, lambda t: t.created_at >= self._since),
            active=take(news),
            still_open=take(mine),
            problems=self._problems,
            try_again=self._try_again,
        )

    def _search(self, name: str, query: str) -> list[GitHubThread]:
        params: dict[str, str | int] = {
            "q": query,
            "sort": "updated",
            "order": "desc",
            "per_page": PAGE,
        }
        found = self._part(name, _Found, "search/issues", params)
        if found is None:
            return []
        if found.incomplete_results:
            self._problems.append(f"GitHub did not finish the search for {name}")
        if found.total_count > len(found.items):
            self._problems.append(
                f"Only {len(found.items)} of {found.total_count} {name} were read"
            )
        return [item.to_thread() for item in found.items if item.html_url.startswith(_WEB)]

    def _failed_runs(self) -> list[FailedRun]:
        """A failure that a later run of the same workflow and branch repaired is left out."""
        newest_first: dict[str, str | int] = {"sort": "pushed", "per_page": PAGE}
        answer = self._part(
            "the list of repositories", _Repos, "user/repos", newest_first, wrap="repos"
        )
        recent = self._since - timedelta(days=_ACTIVE_DAYS)
        repos = [
            repo
            for repo in (answer.repos if answer else [])
            if not repo.archived and repo.pushed_at and repo.pushed_at >= recent
        ]
        if len(repos) > MAX_REPOS:
            self._problems.append(
                f"Checks were read for the {MAX_REPOS} last used of {len(repos)} repositories"
            )
        failed = []
        for repo in repos[:MAX_REPOS]:
            params: dict[str, str | int] = {
                "status": "completed",
                # A run that began before the last update may have failed after it.
                "created": f">={_stamp(self._since - timedelta(days=1))}",
                "per_page": PAGE,
            }
            path = f"repos/{repo.full_name}/actions/runs"
            runs = self._part(f"the checks of {repo.full_name}", _Runs, path, params)
            newest: dict[tuple[int, str | None], _Run] = {}
            for run in runs.workflow_runs if runs else []:
                key = (run.workflow_id, run.head_branch)
                if key not in newest or run.created_at > newest[key].created_at:
                    newest[key] = run
            failed += [
                FailedRun(
                    repo=repo.full_name,
                    workflow=run.name or "workflow",
                    branch=run.head_branch or "",
                    url=run.html_url,
                    finished_at=run.updated_at,
                )
                for run in newest.values()
                if run.conclusion in _FAILED
                and run.updated_at >= self._since
                and run.html_url.startswith(_WEB)
            ]
        return sorted(failed, key=lambda run: run.finished_at, reverse=True)

    def _part[T: _Answer](
        self, name: str, model: type[T], path: str, params: Mapping[str, str | int], wrap: str = ""
    ) -> T | None:
        """`wrap` names the field for an answer that is a plain list."""
        try:
            answer = get(self._send, self._token, path, params)
            if wrap:
                answer = b'{"%s": %s}' % (wrap.encode(), answer)
            return model.model_validate_json(answer)
        except (GitHubSignInNeededError, GitHubUnreachableError):
            raise  # the rest would fail too
        except ValidationError:
            reason = str(GitHubAnswerUnreadableError())
        except GitHubError as error:
            reason = str(error)
            self._try_again |= isinstance(error, GitHubBusyError)
        self._problems.append(f"Could not read {name}: {reason}")
        return None


def _stamp(moment: datetime) -> str:
    return f"{moment.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}"
