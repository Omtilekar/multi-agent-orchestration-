"""The user's real Slack workspace, read with the user's own token."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from html import unescape

from pydantic import Field

from harness.connectors.slack.api import (
    Send,
    SlackAnswerUnreadableError,
    SlackBusyError,
    SlackModel,
    SlackRefusedError,
    read,
    send,
)
from harness.schemas import (
    ConversationKind,
    FoundConversations,
    SlackConversation,
    SlackMessage,
)

MAX_CONVERSATIONS = 45
"""Slack allows about 50 reads per minute."""
MAX_DIRECT = 30
"""Of those, if there are also many channels. Slack lists everybody the user ever wrote with."""
MAX_THREADS = 40
MAX_MESSAGES = 200
"""Per channel or thread, the newest."""
_PAGE = 200
_MAX_PAGES = 5
_PARALLEL = 4

# Everything else is a notice such as "Raj joined the channel".
_WRITTEN = {None, "bot_message", "file_share", "me_message", "thread_broadcast"}
_GONE = {"channel_not_found", "not_in_channel", "thread_not_found", "is_archived"}
_EVERYONE = ("<!here", "<!channel", "<!everyone")
_MARKUP = re.compile(r"<([^<>|]+)(?:\|([^<>]*))?>")


class _Next(SlackModel):
    next_cursor: str = ""


class _Me(SlackModel):
    user_id: str


class _Channel(SlackModel):
    id: str
    name: str = Field(default="", repr=False)
    user: str = ""
    updated: float = 0
    is_user_deleted: bool = False
    is_im: bool = False
    is_mpim: bool = False
    is_private: bool = False

    @property
    def kind(self) -> ConversationKind:
        if self.is_im:
            return ConversationKind.DIRECT
        return ConversationKind.GROUP if self.is_mpim else ConversationKind.CHANNEL


class _Channels(SlackModel):
    channels: list[_Channel]
    response_metadata: _Next = _Next()


class _Profile(SlackModel):
    display_name: str = ""
    real_name: str = ""


class _Person(SlackModel):
    name: str = ""
    profile: _Profile = _Profile()


class _PersonAnswer(SlackModel):
    user: _Person


class _Attachment(SlackModel):
    fallback: str = Field(default="", repr=False)


class _Message(SlackModel):
    ts: str
    subtype: str | None = None
    user: str = ""
    username: str = Field(default="", repr=False)
    text: str = Field(default="", repr=False)
    attachments: tuple[_Attachment, ...] = ()
    files: tuple[SlackModel, ...] = ()
    thread_ts: str = ""
    reply_count: int = 0
    latest_reply: str = ""


class _Messages(SlackModel):
    messages: list[_Message]
    has_more: bool = False
    response_metadata: _Next = _Next()


_UNREAD = _Messages(messages=[], has_more=True)


def _first(channels: list[_Channel]) -> list[_Channel]:
    """What is read if there is too much: direct messages first, but not only those."""
    direct = [channel for channel in channels if channel.is_im or channel.is_mpim]
    others = [channel for channel in channels if not (channel.is_im or channel.is_mpim)]
    others.sort(key=lambda channel: not channel.is_private)
    room = max(MAX_CONVERSATIONS - len(others), min(MAX_DIRECT, MAX_CONVERSATIONS))
    return [*direct[:room], *others][:MAX_CONVERSATIONS]


class SlackWorkspace:
    """Make a new one for each run: it keeps what it has read, in memory only."""

    def __init__(self, token: str, send: Send = send) -> None:
        self._token = token
        self._send = send
        self._read: dict[datetime, FoundConversations] = {}
        self._names: dict[str, str] = {}
        self._throttled = False
        self._me = ""
        self._members: dict[str, _Channel] = {}

    def part(
        self, conversation_id: str, start: datetime, end: datetime
    ) -> SlackConversation | None:
        self._throttled = False
        if not self._me:
            self._me = read(self._send, self._token, "auth.test", {}, _Me).user_id
            self._members = {channel.id: channel for channel in self._channels()[0]}
        channel_id, _, thread = conversation_id.partition(":")
        channel = self._members.get(channel_id)
        if channel is None:
            return None
        oldest, latest = f"{start.timestamp():.6f}", f"{end.timestamp():.6f}"
        if thread:
            page = self._thread(channel, thread, oldest, latest)
        else:
            page = self._history(channel, oldest, latest)
        if self._throttled:
            raise SlackBusyError
        self._learn_names([(channel, page)])
        return self._conversation(channel, thread, page, self._me)

    def _learn_names(
        self, pages: Sequence[tuple[_Channel, _Messages]], pool: ThreadPoolExecutor | None = None
    ) -> None:
        messages = [message for _, page in pages for message in page.messages]
        people = {message.user for message in messages if message.user}
        people |= {channel.user for channel, _ in pages if channel.user}
        people |= {user for m in messages for user in re.findall(r"<@(\w+)", m.text)}
        names = pool.map(self._name, people) if pool else map(self._name, people)
        for user, name in zip(people, names, strict=True):
            self._names[user] = name

    def read(self, since: datetime) -> FoundConversations:
        """The agent may ask again with other words or days, so this goes to Slack only for more days."""
        wider = [start for start in self._read if start <= since]
        if not wider:
            try:
                self._read[since] = self._load(since)
            except SlackBusyError:
                if not self._read:
                    raise
                first = self._read[min(self._read)]  # what there is, and that it is not all
                return first.model_copy(update={"not_read": first.not_read + 1})
            return self._read[since]
        found = self._read[max(wider)]
        recent = [
            conversation.model_copy(
                update={"messages": [m for m in conversation.messages if m.sent_at >= since]}
            )
            for conversation in found.conversations
            if conversation.last_at >= since
        ]
        return found.model_copy(update={"conversations": recent})

    def _load(self, since: datetime) -> FoundConversations:
        self._throttled = False
        me = read(self._send, self._token, "auth.test", {}, _Me).user_id
        channels, not_listed = self._channels()
        chosen = _first(channels)
        oldest = f"{since.timestamp():.6f}"
        with ThreadPoolExecutor(_PARALLEL) as pool:
            histories = list(pool.map(lambda channel: self._history(channel, oldest), chosen))
            started = [
                (channel, message)
                for channel, history in zip(chosen, histories, strict=True)
                for message in history.messages
                if message.reply_count and float(message.latest_reply or 0) >= since.timestamp()
            ]
            started.sort(key=lambda thread: float(thread[1].latest_reply), reverse=True)
            asked = started[:MAX_THREADS]
            threads = list(
                pool.map(lambda thread: self._thread(thread[0], thread[1].ts, oldest), asked)
            )
            found = [
                (channel, "", page)
                for channel, page in zip(chosen, histories, strict=True)
                if page.messages
            ]
            if self._throttled and not found:
                raise SlackBusyError
            found += [
                (channel, message.ts, page)
                for (channel, message), page in zip(asked, threads, strict=True)
                if page.messages
            ]
            self._learn_names([(channel, page) for channel, _, page in found], pool)

        conversations = [
            conversation
            for channel, thread, page in found
            if (conversation := self._conversation(channel, thread, page, me))
        ]
        conversations.sort(key=lambda conversation: conversation.last_at, reverse=True)
        not_read = len(channels) - len(chosen) + len(started) - len(asked) + not_listed
        not_read += sum(page.has_more for page in [*histories, *threads])
        return FoundConversations(conversations=conversations, not_read=not_read)

    def _channels(self) -> tuple[list[_Channel], bool]:
        """What the user is a member of, and whether the list is incomplete."""
        channels: list[_Channel] = []
        cursor = ""
        for _ in range(_MAX_PAGES):
            params = {
                "types": "im,mpim,private_channel,public_channel",
                "exclude_archived": "true",
                "limit": _PAGE,
                "cursor": cursor,
            }
            page = read(self._send, self._token, "users.conversations", params, _Channels)
            channels += page.channels
            cursor = page.response_metadata.next_cursor
            if not cursor:
                break
        channels = [channel for channel in channels if not channel.is_user_deleted]
        channels.sort(key=lambda channel: channel.updated, reverse=True)
        return channels, bool(cursor)

    def _history(self, channel: _Channel, oldest: str, latest: str = "") -> _Messages:
        """The newest messages, newest first."""
        params = {
            "channel": channel.id,
            "oldest": oldest,
            "latest": latest or f"{time.time():.6f}",  # without it, Slack may start from the oldest
            "inclusive": "true",
            "limit": MAX_MESSAGES,
        }
        return self._messages("conversations.history", params)

    def _thread(self, channel: _Channel, thread: str, oldest: str, latest: str = "") -> _Messages:
        """The first message of the thread, and the newest answers. Slack sends the oldest first."""
        params = {"channel": channel.id, "ts": thread, "oldest": oldest, "limit": MAX_MESSAGES}
        params |= {"latest": latest} if latest else {}
        messages: list[_Message] = []
        for _ in range(_MAX_PAGES):
            page = self._messages("conversations.replies", params)
            messages += page.messages
            params["cursor"] = page.response_metadata.next_cursor
            if not page.has_more or not params["cursor"]:
                break
        cut = page.has_more or len(messages) > MAX_MESSAGES + 1
        return _Messages(messages=messages[:1] + messages[1:][-MAX_MESSAGES:], has_more=cut)

    def _messages(self, method: str, params: Mapping[str, object]) -> _Messages:
        """One conversation that cannot be read must not hide the others: it counts as not read."""
        if self._throttled:
            return _UNREAD
        try:
            return read(self._send, self._token, method, params, _Messages)
        except SlackBusyError:
            self._throttled = True
        except SlackAnswerUnreadableError:
            pass
        except SlackRefusedError as error:
            if error.reason in _GONE:
                return _Messages(messages=[])
            if error.reason == "missing_scope":  # the same for all of them
                raise
        return _UNREAD

    def _name(self, user: str) -> str:
        if user in self._names:
            return self._names[user]
        if self._throttled:
            return "somebody"
        try:
            person = read(self._send, self._token, "users.info", {"user": user}, _PersonAnswer).user
        except (SlackRefusedError, SlackBusyError, SlackAnswerUnreadableError):
            return "somebody"
        profile = person.profile
        return profile.display_name or profile.real_name or person.name or "somebody"

    def _conversation(
        self, channel: _Channel, thread: str, page: _Messages, me: str
    ) -> SlackConversation | None:
        messages = [
            SlackMessage(
                author=self._names.get(message.user) or message.username or "a program",
                text=text,
                sent_at=datetime.fromtimestamp(float(message.ts), UTC),
                from_user=message.user == me,
                mentions_user=any(
                    code in message.text for code in (f"<@{me}>", f"<@{me}|", *_EVERYONE)
                ),
            )
            for message in sorted(page.messages, key=lambda message: float(message.ts))
            if message.subtype in _WRITTEN and (text := self._text(message))
        ]
        if not messages:
            return None
        kind = channel.kind
        if kind is ConversationKind.DIRECT:
            name = self._names.get(channel.user, "somebody")
        elif kind is ConversationKind.GROUP:  # Slack's name for it is "mpdm-raj--sofia--om-1"
            name = ", ".join(sorted({m.author for m in messages if not m.from_user})) or "a group"
        else:
            name = f"#{channel.name}"
        return SlackConversation(
            id=f"{channel.id}:{thread}" if thread else channel.id,
            name=name,
            kind=ConversationKind.THREAD if thread else kind,
            direct=channel.is_im or channel.is_mpim,
            messages=messages,
        )

    def _text(self, message: _Message) -> str:
        parts = [message.text] if message.text else [a.fallback for a in message.attachments]
        text = unescape(_MARKUP.sub(self._plain, "\n".join(parts))).strip()
        return f"{text} [with a file]".strip() if message.files else text

    def _plain(self, match: re.Match[str]) -> str:
        """Slack's codes for people, channels and links, as the user sees them."""
        target, label = match[1], match[2] or ""
        if target.startswith("@"):
            return f"@{self._names.get(target[1:], label or 'somebody')}"
        if target.startswith("#"):
            return f"#{label or 'a channel'}"
        if target.startswith("!"):  # <!here>, <!subteam^S1|@design>, <!date^...|Friday>
            return label or f"@{target[1:].partition('^')[0]}"
        return f"{label} ({target})" if label and label != target else target
