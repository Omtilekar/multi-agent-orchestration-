"""Nothing that changes the world outside happens without a yes of the user to exactly that.

Code prepares an action, the page shows all of it, and the yes names what was shown. It counts once, and only for
that: whatever changes in between needs a new yes. No agent gets hold of this.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field
from threading import Lock


@dataclass(frozen=True)
class Proposal[T]:
    action: T
    """Must be immutable, so that what happens is what was shown."""
    id: str = field(default_factory=lambda: secrets.token_urlsafe(16))


class Approvals[T]:
    """In memory only: after a restart, nothing waits any more."""

    def __init__(self) -> None:
        self._waiting: dict[str, Proposal[T]] = {}
        self._lock = Lock()

    def propose(self, about: str, action: T) -> Proposal[T]:
        """Takes the place of an earlier one about the same thing."""
        proposal = Proposal(action)
        with self._lock:
            self._waiting[about] = proposal
        return proposal

    def waiting(self, about: str) -> Proposal[T] | None:
        with self._lock:
            return self._waiting.get(about)

    def withdraw(self, about: str) -> None:
        with self._lock:
            self._waiting.pop(about, None)

    def withdraw_all(self) -> None:
        with self._lock:
            self._waiting.clear()

    def approve(self, about: str, proposal_id: str) -> T | None:
        """The action, for the only time. None if it is not the one that waits."""
        with self._lock:
            proposal = self._waiting.get(about)
            if proposal is None or not secrets.compare_digest(
                proposal.id.encode(), proposal_id.encode()
            ):
                return None
            del self._waiting[about]
            return proposal.action
