"""A made-up inbox, read from a JSON file. Used by tests and by `harness --fake`."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, time, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, NonNegativeInt, TypeAdapter

from harness.connectors.gmail.message import only_address
from harness.schemas import Email, FoundEmails, SenderKind


class _FakeEmail(BaseModel):
    """Dated by age, so the inbox always looks fresh."""

    model_config = ConfigDict(extra="forbid")

    id: str
    days_ago: NonNegativeInt
    at: time
    sender: str
    reply_to: str = ""
    subject: str
    unread: bool = True
    kind: SenderKind = SenderKind.PERSON
    body: str
    hidden_orders: bool = False


_FILE = TypeAdapter(list[_FakeEmail])


class FakeInbox:
    def __init__(self, emails: Sequence[Email]) -> None:
        self._emails = sorted(emails, key=lambda email: email.received_at, reverse=True)

    @classmethod
    def from_file(cls, path: Path, now: datetime) -> FakeInbox:
        """Load the file as it would look at `now`."""
        return cls(
            [
                Email(
                    id=fake.id,
                    sender=fake.sender,
                    subject=fake.subject,
                    received_at=datetime.combine(
                        now.date() - timedelta(days=fake.days_ago), fake.at, now.tzinfo
                    ),
                    unread=fake.unread,
                    kind=fake.kind,
                    body=fake.body,
                    hidden_orders=fake.hidden_orders,
                    answer_to=only_address(fake.reply_to or fake.sender),
                    thread_id=f"thread-{fake.id}",
                )
                for fake in _FILE.validate_json(path.read_bytes())
            ]
        )

    def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> FoundEmails:
        emails = [
            email
            for email in self._emails
            if email.received_at >= since
            and (email.unread or not unread_only)
            and all(
                word.casefold() in f"{email.sender}\n{email.subject}\n{email.body}".casefold()
                for word in words
            )
        ]
        return FoundEmails(emails=emails)

    def ids(self, since: datetime) -> list[str]:
        return [
            email.id
            for email in self._emails
            if email.received_at >= since and email.kind is not SenderKind.ADVERTISING
        ]

    def load(self, ids: Sequence[str]) -> list[Email]:
        emails = {email.id: email for email in self._emails}
        return [emails[email_id] for email_id in ids if email_id in emails]
