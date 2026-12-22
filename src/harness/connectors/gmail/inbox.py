"""What the email tools need from a mailbox. Both the real and the made-up inbox have it."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from harness.schemas import FoundEmails


class InboxError(Exception):
    """The mailbox could not be read.

    `ModelTool` passes on only the class name, so raise a subclass for each cause that the user should
    be able to tell apart. Still keep email text out of the message.
    """


class Inbox(Protocol):
    """Read-only on purpose: there is no method that changes a mailbox."""

    def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> FoundEmails:
        """Emails received since then that contain every word, newest first.

        Runs in a worker thread, and two searches may run at the same time.
        """
        ...
