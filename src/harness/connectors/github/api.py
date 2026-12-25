"""The only place that talks to GitHub. It can only send GET requests to api.github.com."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from harness.connectors.github.source import GitHubError

API_URL = "https://api.github.com/"

_TIMEOUT_S = 20
_RETRY_AFTER_S = (1, 3)


class GitHubUnreachableError(GitHubError):
    def __init__(self) -> None:
        super().__init__("Cannot reach GitHub. Check your internet connection")


class GitHubBusyError(GitHubError):
    def __init__(self) -> None:
        super().__init__("GitHub is busy or has seen too many requests. Try again in a few minutes")


class GitHubSignInNeededError(GitHubError):
    def __init__(self) -> None:
        super().__init__(
            "Not signed in to GitHub, or the token has ended. Run: uv run harness --github-login"
        )


class GitHubRefusedError(GitHubError):
    def __init__(self, status: int) -> None:
        super().__init__(f"GitHub refused the request (HTTP {status}). See docs/github-setup.md")


class GitHubAnswerUnreadableError(GitHubError):
    def __init__(self) -> None:
        super().__init__("GitHub sent an answer that the harness does not understand")


class _NoRedirects(HTTPRedirectHandler):
    """urllib would send the token along to the new address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_opener = build_opener(_NoRedirects)

Send = Callable[[Request], bytes]


def send(request: Request) -> bytes:
    """Send one request and return the body. Raises only the errors above, outside the `except` blocks,
    so that no address with search words is attached."""
    if request.get_method() != "GET" or not request.full_url.startswith(API_URL):
        raise ValueError("not a request the GitHub connector may send")
    failure: GitHubError = GitHubBusyError()
    for wait in (*_RETRY_AFTER_S, None):
        try:
            with _opener.open(request, timeout=_TIMEOUT_S) as response:
                body: bytes = response.read()
                return body
        except HTTPError as error:
            failure = _explain(error)
        except (OSError, HTTPException):  # URLError and timeouts are OSErrors
            failure = GitHubUnreachableError()
        if wait is None or not isinstance(failure, GitHubBusyError):
            break
        time.sleep(wait)
    raise failure


def get(send: Send, token: str, path: str, params: Mapping[str, str | int]) -> bytes:
    """Read from GitHub. There is no function that writes to it."""
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "local-harness",  # GitHub refuses requests without one
        "X-GitHub-Api-Version": "2022-11-28",
    }
    url = f"{API_URL}{path}" + (f"?{urlencode(params)}" if params else "")
    return send(Request(url, headers=headers, method="GET"))  # noqa: S310


def _explain(error: HTTPError) -> GitHubError:
    if error.code == 401:
        return GitHubSignInNeededError()
    used_up = error.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in error.headers
    if error.code == 429 or error.code >= 500 or (error.code == 403 and used_up):
        return GitHubBusyError()
    return GitHubRefusedError(error.code)
