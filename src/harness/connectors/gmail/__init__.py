"""Gmail connector: read-only. `GmailInbox` is the real one, `FakeInbox` is made up."""

from __future__ import annotations

from harness.connectors.gmail.auth import AccessToken, log_in, log_out, secrets_dir
from harness.connectors.gmail.credentials import WindowsSignInStore
from harness.connectors.gmail.fake import FakeInbox
from harness.connectors.gmail.inbox import Inbox, InboxError, MailArchive
from harness.connectors.gmail.real import GmailInbox
from harness.connectors.gmail.tools import EmailTools

__all__ = [
    "AccessToken",
    "EmailTools",
    "FakeInbox",
    "GmailInbox",
    "Inbox",
    "InboxError",
    "MailArchive",
    "WindowsSignInStore",
    "log_in",
    "log_out",
    "secrets_dir",
]
