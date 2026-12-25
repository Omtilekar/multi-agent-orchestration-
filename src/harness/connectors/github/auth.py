"""Keeps the user's own GitHub token, which can only read, in Windows Credential Manager."""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Protocol
from urllib.parse import urlencode

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from harness.connectors.credential_manager import (
    CredentialManagerError,
    delete_entry,
    read_entry,
    write_entry,
)
from harness.connectors.github.api import GitHubAnswerUnreadableError, Send, get, send
from harness.connectors.github.source import GitHubError

ENTRY = "local-harness/github"
"""Its name in Credential Manager."""

NEW_TOKEN_URL = "https://github.com/settings/personal-access-tokens/new?" + urlencode(
    {
        "name": "local-harness",
        "description": "Read-only GitHub updates on my own PC",
        "expires_in": 366,
        # The only permissions the harness asks for. Never add one that writes.
        "actions": "read",
        "issues": "read",
        "pull_requests": "read",
    }
)
"""GitHub's own form for a token, with the permissions filled in."""


class TokenRefusedError(GitHubError):
    def __init__(self) -> None:
        super().__init__(
            "That is not a fine-grained token, which starts with github_pat_. Other kinds can do more"
            " than read, so they are refused. See docs/github-setup.md"
        )


class TokenStoreError(GitHubError):
    pass


class User(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)

    login: str = Field(pattern=r"^[A-Za-z0-9_-]+$")


class TokenStore(Protocol):
    def load(self) -> str | None: ...

    def save(self, token: str) -> None: ...

    def delete(self) -> None:
        """Deleting what is not there is fine."""
        ...


class WindowsTokenStore:
    def __init__(self, entry: str = ENTRY) -> None:
        self._entry = entry

    def load(self) -> str | None:
        with _as_github_error():
            blob = read_entry(self._entry)
        return blob.decode() if blob else None

    def save(self, token: str) -> None:
        with _as_github_error():
            write_entry(self._entry, token.encode(), user="github")

    def delete(self) -> None:
        with _as_github_error():
            delete_entry(self._entry)


@contextmanager
def _as_github_error() -> Iterator[None]:
    try:
        yield
    except CredentialManagerError as error:
        raise TokenStoreError(str(error)) from None


def log_in(token: str, store: TokenStore, send: Send = send) -> str:
    """Try the token, store it and return the name of the account."""
    if not re.fullmatch(r"github_pat_[A-Za-z0-9_]+", token):
        raise TokenRefusedError
    login = who_am_i(token, send)
    store.save(token)
    return login


def who_am_i(token: str, send: Send) -> str:
    answer = get(send, token, "user", {})
    try:
        return User.model_validate_json(answer).login
    except ValidationError:
        raise GitHubAnswerUnreadableError from None
