"""Sends a reply that the user has approved. Never import this from an agent."""

from __future__ import annotations

from harness.connectors.outbox.auth import log_in, log_out, sending_store, sending_token
from harness.connectors.outbox.compose import answer
from harness.connectors.outbox.fake import FakeOutbox
from harness.connectors.outbox.google import MaybeSentError, OutboxError
from harness.connectors.outbox.outbox import Outbox
from harness.connectors.outbox.real import GmailOutbox

__all__ = [
    "FakeOutbox",
    "GmailOutbox",
    "MaybeSentError",
    "Outbox",
    "OutboxError",
    "answer",
    "log_in",
    "log_out",
    "sending_store",
    "sending_token",
]
