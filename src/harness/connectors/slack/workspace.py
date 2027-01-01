"""What the Slack tool needs from a workspace. Both the real and the made-up one have it."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from harness.schemas import FoundConversations, SlackConversation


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

    def part(
        self, conversation_id: str, start: datetime, end: datetime
    ) -> SlackConversation | None:
        """The messages of one conversation from `start` until before `end`, for the search. A thread also has its
        first message, whenever that was. None if there is nothing, or the user can no longer read it."""
        ...
