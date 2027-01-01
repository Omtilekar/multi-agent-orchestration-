"""What the search can find: mail, Slack messages and notes, each cut into passages in the same way every time.

The index keeps only the place of a passage. To show one, its document is read again and cut again.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Container, Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol

from harness.connectors.gmail import MailArchive
from harness.connectors.gmail.tools import short_header, visible, why_withheld
from harness.connectors.slack import Workspace
from harness.connectors.slack.real import MAX_MESSAGES
from harness.connectors.slack.tools import MAX_MESSAGE_CHARS, author_name
from harness.core.injection import gives_orders_to_an_ai
from harness.memory.notes import NoteBook
from harness.schemas import ConversationKind, Email, Note, SlackConversation, SlackMessage
from harness.schemas.search import Document, SearchSource

MAX_PIECE_CHARS = 900
MAX_PIECES = 12
"""Of one document. Longer mails are mostly attached reports or terms."""
MAX_THREAD_TITLE_CHARS = 100
_LOADED_AT_ONCE = 20

_QUOTED = re.compile(r"\s*>")
_QUOTE_STARTS = re.compile(r"\s*(?:On|Am|Le|El) .{5,200}(?:wrote|schrieb.*|écrit|escribió)\s*:\s*")
_OLDER_MAIL = re.compile(r"\s*-{2,}\s*(?:Original Message|Forwarded message)\s*-{2,}\s*", re.I)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


@dataclass(frozen=True)
class Listing:
    there: frozenset[str] | None
    """The IDs of all documents that there are. None if the source cannot tell."""
    new: Iterator[Document]
    """What may be new or changed. Read while it is used."""
    count: int
    """How many `new` has at most."""


class Shelf(Protocol):
    """One source of documents, read-only."""

    source: SearchSource

    def look(self, since: datetime, known: Container[str]) -> Listing:
        """`known` are the IDs that are in the index already."""
        ...

    def load(self, ids: Sequence[str]) -> list[Document]:
        """Those that are still there."""
        ...


class MailShelf:
    source = SearchSource.MAIL

    def __init__(self, archive: MailArchive) -> None:
        self._archive = archive

    def look(self, since: datetime, known: Container[str]) -> Listing:
        ids = self._archive.ids(since)
        new = [email_id for email_id in ids if email_id not in known]  # a mail never changes

        def documents() -> Iterator[Document]:
            for start in range(0, len(new), _LOADED_AT_ONCE):
                some = new[start : start + _LOADED_AT_ONCE]
                found = {document.id: document for document in self.load(some)}
                for email_id in some:  # one that cannot be read is not tried again every hour
                    yield found.get(email_id) or Document(
                        source=self.source, id=email_id, happened_at=datetime.now(UTC)
                    )

        return Listing(frozenset(ids), documents(), len(new))

    def load(self, ids: Sequence[str]) -> list[Document]:
        return [mail_document(email) for email in self._archive.load(ids)]


class SlackShelf:
    """A document is one day (in UTC) of one conversation, so that a new message does not change the older ones."""

    source = SearchSource.SLACK

    def __init__(self, workspace: Workspace) -> None:
        self._workspace = workspace

    def look(self, since: datetime, known: Container[str]) -> Listing:
        found = self._workspace.read(since)
        documents = [
            document
            for conversation in found.conversations
            for document in self._days(conversation, since, known)
        ]
        return Listing(None, iter(documents), len(documents))

    def load(self, ids: Sequence[str]) -> list[Document]:
        found = []
        for own_id in ids:
            conversation_id, _, day = own_id.rpartition("/")
            start = _start_of(date.fromisoformat(day))
            part = self._workspace.part(conversation_id, start, start + timedelta(days=1))
            if part:
                found.append(slack_document(part, start.date()))
        return found

    def _days(
        self, conversation: SlackConversation, since: datetime, known: Container[str]
    ) -> Iterator[Document]:
        days = sorted({_day(message) for message in conversation.messages})
        # Slack gives only the newest messages, so of the first day there may be more in the index than here.
        cut = days[0] if len(conversation.messages) >= MAX_MESSAGES else None
        for day in days:
            if _start_of(day) < since:  # not the whole day, or the start of an older thread
                continue
            document = slack_document(conversation, day)
            if day != cut or document.id not in known:
                yield document


class NoteShelf:
    source = SearchSource.NOTE

    def __init__(self, book: NoteBook) -> None:
        self._book = book

    def look(self, since: datetime, known: Container[str]) -> Listing:
        notes = self._book.in_use()
        ids = frozenset(str(note.id) for note in notes)
        return Listing(ids, map(note_document, notes), len(notes))

    def load(self, ids: Sequence[str]) -> list[Document]:
        notes = {str(note.id): note for note in self._book.in_use()}
        return [note_document(notes[own_id]) for own_id in ids if own_id in notes]


def mail_document(email: Email) -> Document:
    """Without passages if it gives orders to an AI: then no search finds it."""
    pieces: list[str] = []
    if why_withheld(email) is None:
        pieces = cut(without_quotes(visible(email.body)).splitlines()) or [""]  # the subject counts
    return Document(
        source=SearchSource.MAIL,
        id=email.id,
        title=short_header(email.subject),
        author=short_header(email.sender),
        happened_at=email.received_at,
        pieces=pieces,
        email=email if pieces else None,
    )


def slack_document(conversation: SlackConversation, day: date) -> Document:
    name = author_name(conversation.name)
    messages = [message for message in conversation.messages if _day(message) == day]
    if conversation.kind is ConversationKind.THREAD:
        about = _slack_line(conversation.messages[0])
        if not gives_orders_to_an_ai(about):
            name = f"{name}, thread on: {about[:MAX_THREAD_TITLE_CHARS]}"
    lines = [_slack_line(message) for message in messages]
    lines = [line for line in lines if not gives_orders_to_an_ai(line)]
    if gives_orders_to_an_ai("\n".join([name, *lines])):  # spread over several, or in the name
        name, lines = "A conversation", []
    return Document(
        source=SearchSource.SLACK,
        id=f"{conversation.id}/{day.isoformat()}",
        title=name,
        happened_at=messages[-1].sent_at if messages else _start_of(day),
        pieces=cut(lines),
    )


def note_document(note: Note) -> Document:
    return Document(
        source=SearchSource.NOTE,
        id=str(note.id),
        title=f"Your note about {note.person}" if note.person else "Your note",
        happened_at=note.created_at,
        pieces=[f"{note.person}: {note.text}" if note.person else note.text],
    )


def without_quotes(text: str) -> str:
    """Without the earlier mails that a reply repeats: those are in the index themselves. The whole text if nothing else
    is in it."""
    kept: list[str] = []
    for line in text.splitlines():
        if _OLDER_MAIL.fullmatch(line) and any(map(str.strip, kept)):
            break
        if not (_QUOTED.match(line) or _QUOTE_STARTS.fullmatch(line)):
            kept.append(line)
    return "\n".join(kept) if any(map(str.strip, kept)) else text


def cut(lines: Iterable[str]) -> list[str]:
    """Passages of whole lines, or of whole sentences where a line is too long."""
    pieces: list[str] = []
    piece = ""
    for line in lines:
        for part in _parts(line.strip()):
            if piece and len(piece) + 1 + len(part) > MAX_PIECE_CHARS:
                pieces.append(piece)
                piece = ""
            piece = f"{piece}\n{part}" if piece else part
    return [*pieces, *([piece] if piece else [])][:MAX_PIECES]


def _parts(line: str) -> Iterator[str]:
    part = ""
    for sentence in _SENTENCE_END.split(line) if len(line) > MAX_PIECE_CHARS else [line]:
        while len(sentence) > MAX_PIECE_CHARS:
            if part:
                yield part
                part = ""
            yield sentence[:MAX_PIECE_CHARS]
            sentence = sentence[MAX_PIECE_CHARS:]
        if part and len(part) + 1 + len(sentence) > MAX_PIECE_CHARS:
            yield part
            part = ""
        part = f"{part} {sentence}" if part else sentence
    if part:
        yield part


def _slack_line(message: SlackMessage) -> str:
    author = "You (the user)" if message.from_user else author_name(message.author)
    return f"{author}: {' '.join(visible(message.text)[:MAX_MESSAGE_CHARS].split())}"


def _day(message: SlackMessage) -> date:
    return message.sent_at.astimezone(UTC).date()


def _start_of(day: date) -> datetime:
    return datetime.combine(day, time(), UTC)


type Shelves = Callable[[], Sequence[Shelf]]
"""Opens the sources that are connected."""
