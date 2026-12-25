"""Messages of the GitHub connector. Titles and names in them are written by anyone who uses GitHub."""

from __future__ import annotations

from enum import StrEnum

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field


class _GitHubModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ThreadKind(StrEnum):
    ISSUE = "issue"
    PULL_REQUEST = "pull request"


class ThreadState(StrEnum):
    OPEN = "open"
    DRAFT = "draft"
    CLOSED = "closed"
    MERGED = "merged"


class GitHubThread(_GitHubModel):
    """An issue or a pull request."""

    kind: ThreadKind
    repo: str
    """Such as `owner/name`."""
    number: int
    title: str
    author: str
    state: ThreadState
    url: str = Field(pattern=r"^https://github\.com/")
    created_at: AwareDatetime
    updated_at: AwareDatetime
    closed_at: AwareDatetime | None = None


class FailedRun(_GitHubModel):
    """The newest run of a workflow on a branch, if it failed."""

    repo: str
    workflow: str
    branch: str
    url: str = Field(pattern=r"^https://github\.com/")
    finished_at: AwareDatetime


class GitHubUpdate(_GitHubModel):
    """Each thread is only in the first list that it fits."""

    login: str
    since: AwareDatetime
    until: AwareDatetime
    to_review: list[GitHubThread] = []
    """Open pull requests that wait for the user's review, however old."""
    assigned: list[GitHubThread] = []
    """Open and assigned to the user, however old."""
    failed_runs: list[FailedRun] = []
    finished: list[GitHubThread] = []
    """Merged or closed since then."""
    new: list[GitHubThread] = []
    active: list[GitHubThread] = []
    """Older ones that changed since then."""
    still_open: list[GitHubThread] = []
    """The user's own open pull requests without any news."""
    problems: list[str] = []
    """What could not be read or was left out, in our own words and repository names."""
    try_again: bool = False
    """Something was missed only because GitHub was busy, so the next update should cover it."""
