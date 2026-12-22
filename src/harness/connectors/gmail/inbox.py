"""What the email tools need from a mailbox. The fake inbox has it now, real Gmail will in M1."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from harness.schemas import Email


class InboxError(Exception):
    """The mailbox could not be read. ADK logs the message, so never put email text in it."""


class Inbox(Protocol):
    """Read-only on purpose: there is no method that changes a mailbox."""

    def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> list[Email]:
        """Emails received since then that contain every word, newest first."""
        ...
