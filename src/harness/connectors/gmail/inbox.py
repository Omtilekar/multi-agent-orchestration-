"""What the email tools need from a mailbox. Both the real and the made-up inbox have it."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Protocol

from harness.schemas import Email, FoundEmails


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


class MailArchive(Protocol):
    """For the search index: all mail of a time, without adverts, drafts, spam and the trash. Read-only too."""

    def ids(self, since: datetime) -> list[str]:
        """The newest first."""
        ...

    def load(self, ids: Sequence[str]) -> list[Email]:
        """Those that are still there and can be read, in this order."""
        ...
