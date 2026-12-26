"""Pretends to send. Used by tests and by `harness --home --fake`."""

from __future__ import annotations

from harness.schemas import NewReply


class FakeOutbox:
    def __init__(self) -> None:
        self.sent: list[NewReply] = []

    def send(self, reply: NewReply) -> None:
        self.sent.append(reply)
