"""What the harness needs to send mail. Both the real and the made-up one have it."""

from __future__ import annotations

from typing import Protocol

from harness.schemas import NewReply


class Outbox(Protocol):
    def send(self, reply: NewReply) -> None:
        """Only for a reply that the user has approved. Never give this to an agent. Raises `OutboxError`."""
        ...
