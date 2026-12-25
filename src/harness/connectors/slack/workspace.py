"""What the Slack tool needs from a workspace. Both the real and the made-up one have it."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from harness.schemas import FoundConversations


class SlackError(Exception):
    """Slack could not be read.

    `ModelTool` passes on only the class name, so raise a subclass for each cause that the user should
    be able to tell apart. Keep text from Slack out of the message.
    """


class Workspace(Protocol):
    """Read-only on purpose: there is no method that posts or changes anything."""

    def read(self, since: datetime) -> FoundConversations:
        """Every conversation of the user with a message since then. Runs in a worker thread."""
        ...
