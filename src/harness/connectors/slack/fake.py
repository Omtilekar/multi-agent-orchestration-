"""A made-up workspace, read from a JSON file. Used by tests and by `harness --fake`."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, time, timedelta
from pathlib import Path

from pydantic import BaseModel, ConfigDict, NonNegativeInt, TypeAdapter

from harness.schemas import (
    ConversationKind,
    FoundConversations,
    SlackConversation,
    SlackMessage,
)


class _FakeMessage(BaseModel):
    """Dated by age, so the workspace always looks fresh."""

    model_config = ConfigDict(extra="forbid")

    days_ago: NonNegativeInt
    at: time
    author: str
    text: str
    from_user: bool = False
    mentions_user: bool = False


class _FakeConversation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    kind: ConversationKind
    messages: list[_FakeMessage]


_FILE = TypeAdapter(list[_FakeConversation])


class FakeWorkspace:
    def __init__(self, conversations: Sequence[SlackConversation]) -> None:
        self._conversations = conversations

    @classmethod
    def from_file(cls, path: Path, now: datetime) -> FakeWorkspace:
        """Load the file as it would look at `now`."""
        return cls(
            [
                SlackConversation(
                    id=fake.id,
                    name=fake.name,
                    kind=fake.kind,
                    direct=fake.kind in (ConversationKind.DIRECT, ConversationKind.GROUP),
                    messages=[
                        SlackMessage(
                            author=message.author,
                            text=message.text,
                            sent_at=datetime.combine(
                                now.date() - timedelta(days=message.days_ago),
                                message.at,
                                now.tzinfo,
                            ),
                            from_user=message.from_user,
                            mentions_user=message.mentions_user,
                        )
                        for message in fake.messages
                    ],
                )
                for fake in _FILE.validate_json(path.read_bytes())
            ]
        )

    def read(self, since: datetime) -> FoundConversations:
        found = []
        for conversation in self._conversations:
            recent = [message for message in conversation.messages if message.sent_at >= since]
            if recent:
                found.append(conversation.model_copy(update={"messages": recent}))
        found.sort(key=lambda conversation: conversation.last_at, reverse=True)
        return FoundConversations(conversations=found)

    def part(
        self, conversation_id: str, start: datetime, end: datetime
    ) -> SlackConversation | None:
        for conversation in self._conversations:
            if conversation.id == conversation_id:
                messages = [
                    message
                    for number, message in enumerate(conversation.messages)
                    if start <= message.sent_at < end
                    or (conversation.kind is ConversationKind.THREAD and number == 0)
                ]
                return conversation.model_copy(update={"messages": messages}) if messages else None
        return None
