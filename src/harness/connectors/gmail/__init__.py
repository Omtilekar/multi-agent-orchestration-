"""Gmail connector: read-only. Only a made-up inbox so far, real Gmail comes in M1."""

from __future__ import annotations

from harness.connectors.gmail.fake import FakeInbox
from harness.connectors.gmail.inbox import Inbox, InboxError
from harness.connectors.gmail.tools import EmailTools

__all__ = ["EmailTools", "FakeInbox", "Inbox", "InboxError"]
