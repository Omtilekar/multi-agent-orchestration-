"""The Slack agent's only tool, and what it has shown the model so far."""

from __future__ import annotations

import asyncio
import re
import unicodedata
from collections.abc import Sequence
from datetime import datetime, timedelta

from harness.connectors.gmail.tools import describe_time, visible
from harness.connectors.slack.workspace import Workspace
from harness.core.injection import Reason, may_give_orders_to_an_ai, why_it_gives_orders
from harness.schemas import (
    ConversationKind,
    ConversationView,
    SlackConversation,
    SlackMessage,
    SlackSearchResult,
)

MAX_DAYS = 30
MAX_SHOWN = 10
"""Messages per conversation."""
MAX_MESSAGE_CHARS = 500
MAX_NAME_CHARS = 80
NOT_SHOWN = "[message withheld]"
"""Says no more, or the critic would take it for an order itself."""

_TAG = "untrusted_slack"
_TAG_IN_TEXT = re.compile(r"untrusted_\w+", re.IGNORECASE)


class SlackTools:
    """Make a new one for each run: it numbers the conversations and keeps to a text budget.

    `max_bytes` covers all searches of one prompt together, because every result stays in it.
    """

    def __init__(self, workspace: Workspace, now: datetime, max_bytes: int) -> None:
        self._workspace = workspace
        self.now = now
        self._max_bytes = max_bytes
        self._bytes_left = max_bytes
        self._left_out: set[str] = set()
        self._not_read = 0
        self._numbers: dict[str, int] = {}
        self._views: dict[str, ConversationView] = {}
        self.shown: dict[int, SlackConversation] = {}
        """Every conversation the model has seen, by the number it was given."""
        self.withheld: dict[int, Reason] = {}
        """The shown conversations with a message that gives orders to an AI, and how. The model does not get
        the text of that message."""
        self.in_doubt: set[int] = set()
        """The shown conversations that may have one."""
        self.searches = 0
        """In this prompt."""

    def start_prompt(self) -> None:
        """The model starts again with an empty context, so the whole budget is free."""
        self._bytes_left = self._max_bytes
        self.searches = 0

    @property
    def left_out(self) -> int:
        """Conversations that matched a search but were never shown, or that were not read."""
        return len(self._left_out - self._numbers.keys()) + self._not_read

    def views(self) -> list[ConversationView]:
        """All text that the model has seen, as it saw it. A conversation can be in it twice, with other
        messages."""
        return list(self._views.values())

    async def search_slack(
        self, words: str = "", days: int = 7, to_me_only: bool = False
    ) -> SlackSearchResult:
        """Read the user's Slack. Returns matching conversations, the ones that concern the user first.

        Args:
            words: One or two plain words that must all appear in the conversation, such as a person, a
                channel or a topic. Leave empty to get every conversation.
            days: How many days to look back. 1 is today only, 2 is today and yesterday.
            to_me_only: Set to true to get only direct messages and conversations that mention the user.
        """
        midnight = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        since = midnight - timedelta(days=min(max(days, 1), MAX_DAYS) - 1)
        # In a thread, so the wait for Slack does not hold up other agents.
        found = await asyncio.to_thread(self._workspace.read, since)
        self.searches += 1
        self._not_read = max(self._not_read, found.not_read)

        wanted = [word.casefold().lstrip("#@") for word in words.split()]
        matches = [
            conversation
            for conversation in found.conversations
            if _has_all(conversation, wanted) and (not to_me_only or _rank(conversation) == 0)
        ]
        views = []
        missed = withheld = 0
        for conversation in sorted(matches, key=_rank):  # keeps the newest first in each group
            view, orders, doubt = self._view(conversation, wanted)
            size = len(view.model_dump_json().encode())
            if size > self._bytes_left:
                missed += 1
                self._left_out.add(conversation.id)
                continue
            self._bytes_left -= size
            self._numbers[conversation.id] = view.number
            before = self.shown.get(view.number)
            if before is None or len(before.messages) < len(conversation.messages):
                self.shown[view.number] = conversation  # with all that was seen of it
            self._views[view.text] = view
            views.append(view)
            if orders:
                withheld += 1
                self.withheld[view.number] = orders
            if doubt:
                self.in_doubt.add(view.number)
        return SlackSearchResult(
            conversations=views, left_out=missed + found.not_read, withheld=withheld
        )

    def _view(
        self, conversation: SlackConversation, wanted: Sequence[str]
    ) -> tuple[ConversationView, Reason | None, bool]:
        """Also why a message in it is withheld, if one is, and whether one may give orders to an AI."""
        messages = conversation.messages
        chosen = _chosen(conversation, wanted)
        name = author_name(conversation.name)
        reasons = [why_it_gives_orders(f"{message.author}\n{message.text}") for message in chosen]
        shown = [message for message, why in zip(chosen, reasons, strict=True) if why is None]
        lines = [
            self._line(message) if message in shown else f"[{self._time(message)}] {NOT_SHOWN}"
            for message in chosen
        ]
        orders = next(filter(None, reasons), None)
        together = "\n".join([name, *(visible(message.text) for message in shown)])
        if spread := why_it_gives_orders(together):  # over several messages, or in the name
            name, lines, orders, together = "a conversation", [NOT_SHOWN], spread, ""
        text = _TAG_IN_TEXT.sub("[removed]", "\n".join([f"In: {name}", *lines]))
        view = ConversationView(
            number=self._numbers.get(conversation.id, len(self._numbers) + 1),
            kind=conversation.kind,
            last_message=describe_time(conversation.last_at, self.now),
            you_wrote_last=messages[-1].from_user,
            mentions_you=any(message.mentions_user for message in messages),
            cut=len(chosen) < len(messages)
            or any(len(message.text) > MAX_MESSAGE_CHARS for message in chosen),
            text=f"<{_TAG}>\n{text}\n</{_TAG}>",
        )
        return view, orders, may_give_orders_to_an_ai(together)

    def _line(self, message: SlackMessage) -> str:
        author = "You (the user)" if message.from_user else author_name(message.author)
        text = " ".join(visible(message.text)[:MAX_MESSAGE_CHARS].split())
        return f"[{self._time(message)}] {author}: {text}"

    def _time(self, message: SlackMessage) -> str:
        return f"{message.sent_at.astimezone(self.now.tzinfo):%a %Y-%m-%d %H:%M}"


def author_name(text: str) -> str:
    """On one line and without brackets, so that nobody can call themselves "You (the user)"."""
    kept = re.sub(r"[()\[\]:]", " ", unicodedata.normalize("NFKC", visible(text)))
    return " ".join(kept.split())[:MAX_NAME_CHARS] or "somebody"


def _plain(message: SlackMessage) -> str:
    return visible(f"{message.author}\n{message.text}")


def _has_all(conversation: SlackConversation, wanted: Sequence[str]) -> bool:
    text = "\n".join([conversation.name, *map(_plain, conversation.messages)]).casefold()
    return all(word in text for word in wanted)


def _rank(conversation: SlackConversation) -> int:
    """What concerns the user first: it gets the text budget first."""
    if conversation.direct or any(message.mentions_user for message in conversation.messages):
        return 0
    return 1 if any(message.from_user for message in conversation.messages) else 2


def _chosen(conversation: SlackConversation, wanted: Sequence[str]) -> list[SlackMessage]:
    """The newest messages, those with the wanted words, and the one that a thread is about."""
    messages = conversation.messages
    hits = [
        number
        for number, message in enumerate(messages)
        if any(word in _plain(message).casefold() for word in wanted)
    ][-MAX_SHOWN // 2 :]
    if conversation.kind is ConversationKind.THREAD and 0 not in hits:
        hits = [0, *hits]
    newest = range(len(messages) - 1, -1, -1)
    numbers = list(dict.fromkeys([*hits, *newest]))[:MAX_SHOWN]
    return [messages[number] for number in sorted(numbers)]
