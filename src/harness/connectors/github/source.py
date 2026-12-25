"""What the GitHub update needs from GitHub. Both the real and the made-up one have it."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from harness.schemas import GitHubUpdate


class GitHubError(Exception):
    """GitHub could not be read. The message is for the user and holds nothing that GitHub sent."""


class GitHub(Protocol):
    """Read-only on purpose: there is no method that changes anything."""

    def read_updates(self, since: datetime, until: datetime) -> GitHubUpdate:
        """What happened since then, and what waits for the user. Blocks, so run it in a thread."""
        ...
