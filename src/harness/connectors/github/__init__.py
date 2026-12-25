"""GitHub connector: read-only. `RealGitHub` is the real one, `FakeGitHub` is made up."""

from __future__ import annotations

from harness.connectors.github.auth import (
    NEW_TOKEN_URL,
    TokenStore,
    WindowsTokenStore,
    log_in,
)
from harness.connectors.github.fake import FakeGitHub
from harness.connectors.github.real import RealGitHub
from harness.connectors.github.source import GitHub, GitHubError

__all__ = [
    "NEW_TOKEN_URL",
    "FakeGitHub",
    "GitHub",
    "GitHubError",
    "RealGitHub",
    "TokenStore",
    "WindowsTokenStore",
    "log_in",
]
