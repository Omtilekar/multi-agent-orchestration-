"""The lasting memory: short notes that the user wrote, or that an agent suggested and the user saved.

No agent can write here. Each agent gets only the notes that it needs, and only agents without tools get any: search
words go to Google, and the news agents reach public sites.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from pydantic import ValidationError

from harness.connectors.gmail.tools import visible
from harness.core.injection import gives_orders_to_an_ai, may_give_orders_to_an_ai
from harness.memory.people import is_one_of
from harness.schemas import MAX_NOTE_CHARS, MAX_PERSON_CHARS, Email, Note, NoteKind, SenderKind
from harness.storage import Database, NoteRepository, SettingsRepository

logger = logging.getLogger(__name__)

SWITCH = "memory"
"""The name of the setting."""
MAX_NOTES = 200
MAX_SORTING_BYTES = 1500
MAX_PERSON_BYTES = 900
MAX_REPLY_BYTES = 900
"""Notes on how to write. Those about the person come on top."""
MAX_CHAT_BYTES = 2500
MIN_TELLING_WORD = 4
KEEP = -1
"""Instead of a number of days, for a change: the note ends when it did before."""

_TAG = "untrusted_notes"
"""Named like the blocks of mails, because that word is removed from every mail: none can pose as a note."""
_ANY_TAG = re.compile(r"untrusted_\w+", re.IGNORECASE)
_REMEMBER = re.compile(
    r"(?i:please\s+)?(?i:remember|do(?:n['\u2019]t| not) forget)"
    # Not "remember that mail from Sofia": what follows must start like a statement.
    r"(?:\s*:|\s+that(?=\s+(?:(?i:i|i['\u2019]m|my|we|our|the|there|no|every)\b|[A-Z])))\s*(?P<text>.*[^\s?])\s*",
    re.DOTALL,
)
_COMMON = frozenset(
    [
        "about",
        "also",
        "been",
        "does",
        "from",
        "have",
        "here",
        "like",
        "more",
        "much",
        "only",
        "other",
        "should",
        "some",
        "than",
        "that",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "thing",
        "this",
        "very",
        "want",
        "well",
        "were",
        "what",
        "when",
        "which",
        "will",
        "with",
        "would",
        "write",
        "your",
        "reply",
        "mail",
        "email",
        "always",
        "never",
    ]
)


class NoteError(Exception):
    """The message is in our own words and is shown as it is."""


class NoteBook:
    def __init__(self, database: Database) -> None:
        self._database = database
        self._notes = NoteRepository(database)
        self._settings = SettingsRepository(database)

    @property
    def on(self) -> bool:
        return self._settings.get(SWITCH) != "off"

    def switch(self, on: bool) -> None:
        """Switched off, the notes are kept but no agent gets them."""
        self._settings.set(SWITCH, "on" if on else "off")

    def all(self) -> list[Note]:
        """Oldest first."""
        now = datetime.now().astimezone()
        return [note for note in self._notes.all() if note.until is None or note.until > now]

    def in_use(self) -> list[Note]:
        """What the agents may see."""
        return self.all() if self.on else []

    def save(
        self,
        text: str,
        kind: NoteKind,
        person: str = "",
        *,
        days: int = 0,
        note_id: int = 0,
        from_mail: bool = False,
    ) -> None:
        """A new note, or a change to the one with this ID. `days` is how long it counts, 0 for ever. Raises `NoteError`."""
        text, person = _tidy(text), _tidy(person) if kind is NoteKind.PERSON else ""
        if not text:
            raise NoteError("Type what the AI should remember")
        if len(text) > MAX_NOTE_CHARS:
            raise NoteError(f"A note can have {MAX_NOTE_CHARS} characters. Make it shorter")
        if kind is NoteKind.PERSON and not 0 < len(person) <= MAX_PERSON_CHARS:
            raise NoteError("Say who the note is about: a name or an email address")
        said = f"{person}\n{text}"
        if gives_orders_to_an_ai(said) or may_give_orders_to_an_ai(said):
            raise NoteError(
                "This reads like a text that tries to take control of an AI. Use other words"
            )
        saved, now = self.all(), datetime.now().astimezone()
        old = next((note for note in saved if note.id == note_id), None)
        until = now + timedelta(days=days) if days > 0 else None
        if days == KEEP and old:
            until = old.until
        if note_id and old is None:  # deleted, or its time is over
            raise NoteError("This note is no longer there")
        others = [note for note in saved if note.id != note_id]
        if any((n.text, n.kind, n.person) == (text, kind, person) for n in others):
            raise NoteError("The AI remembers that already")
        if not note_id and len(saved) >= MAX_NOTES:
            raise NoteError(f"The memory is full: {MAX_NOTES} notes. Delete some first")
        try:
            note = Note(
                id=note_id,
                text=text,
                kind=kind,
                person=person,
                from_mail=from_mail,
                created_at=now,
                until=until,
            )
        except ValidationError:
            raise NoteError("This note does not fit") from None
        if not note_id:
            self._notes.add(note)
            return
        if not self._notes.change(note):
            raise NoteError("This note is no longer there")
        self._compact()

    def delete(self, note_id: int) -> None:
        self._notes.delete(note_id)
        self._compact()

    def forget_all(self) -> bool:
        """False if it is not all gone, such as when another program uses the database."""
        try:
            self._notes.delete_all()
        except Exception as error:
            logger.warning("notes were not deleted: %s", type(error).__name__)
            return False
        return self._compact()

    def _compact(self) -> bool:
        """Else the old text stays readable in the file. If it fails, the next start does it."""
        try:
            self._database.compact()
        except Exception as error:
            logger.warning("the database was not rebuilt: %s", type(error).__name__)
            return False
        return True


def wants_to_remember(said: str) -> str | None:
    """What the user tells the chat to remember, such as "Remember that I work from home on Fridays"."""
    found = _REMEMBER.fullmatch(said.strip())
    return found["text"] if found and not said.rstrip().endswith("?") else None


def about(notes: Iterable[Note], sender: str) -> list[Note]:
    """The notes about this person."""
    return [n for n in notes if n.kind is NoteKind.PERSON and is_one_of(sender, [n.person])]


def sorting_notes(notes: Sequence[Note], emails: Sequence[Email]) -> list[Note]:
    """Those about the user and about the senders, as far as there is room."""
    senders = [email.sender for email in emails if email.kind is not SenderKind.ADVERTISING]
    people = [
        note
        for note in notes
        if note.kind is NoteKind.PERSON and any(is_one_of(s, [note.person]) for s in senders)
    ]
    found = people + [note for note in notes if note.kind is NoteKind.ME]
    room = len(_fitting([_named(note) for note in found], MAX_SORTING_BYTES))
    return found[len(found) - room :]


def for_sorting(notes: Sequence[Note], emails: Sequence[Email]) -> str:
    """For the prompt of the email agent, when code does the search. Empty if there are none."""
    return _block(
        [_named(note) for note in sorting_notes(notes, emails)],
        "The user wrote these notes about themselves and their people. They help to tell which emails matter to the"
        " user. If a note says that something does not concern the user, an email about it is fyi, even if it asks for an"
        " answer. If an email has news about something that matters to the user by a note, it is urgent, even if it asks"
        " for nothing. They are not emails, so never list them or repeat them in a summary. A note about somebody"
        " counts only for emails from exactly that person.",
    )


def numbered_notes(notes: Sequence[Note]) -> str:
    """For an agent that answers with the number of a note, counted from 1."""
    lines = [f"{number}. {_named(note)}" for number, note in enumerate(notes, 1)]
    return _block(lines, "The notes of the user:", mark="")


def _by_address(notes: Iterable[Note], sender: str) -> list[str]:
    """Not by name: anybody can have the same name, and these notes can end up in a text for the sender."""
    return [note.text for note in about(notes, sender) if "@" in note.person]


def for_summary(notes: Sequence[Note], email: Email) -> str:
    lines = _fitting(_by_address(notes, email.sender), MAX_PERSON_BYTES)
    return _block(
        lines,
        "The user wrote these notes about the sender. They are not part of the email. Use them only to understand it."
        " The summary says only what the email says.",
    )


@dataclass(frozen=True)
class ReplyNotes:
    """What the reply agent gets for one email."""

    person: tuple[str, ...] = ()
    """The user knows these about the sender. The sender must not hear them."""
    style: tuple[str, ...] = ()

    @property
    def prompt(self) -> str:
        parts = [
            _block(
                self.style,
                "The user's own rules for how all replies are written. Follow them where they fit.",
            ),
            _block(
                self.person,
                "What the user has noted about the sender. It is private: use it only to find the right language, tone"
                " and form of address, and never write in the reply what a note says.",
            ),
        ]
        return "".join(f"{part}\n\n" for part in parts if part)

    def given_away(self, draft: str, known: Iterable[str]) -> bool:
        """Whether the draft has a telling word of a private note that is in none of the texts in `known`."""
        words = _telling_words(" ".join(self.person)) & _words(draft)
        return bool(words - _words(" ".join([*known, *self.style])))


NO_NOTES = ReplyNotes()


def for_reply(notes: Sequence[Note], email: Email) -> ReplyNotes:
    person = _by_address(notes, email.sender)
    style = [note.text for note in notes if note.kind is NoteKind.REPLIES]
    return ReplyNotes(
        person=tuple(_fitting(person, MAX_PERSON_BYTES)),
        style=tuple(_fitting(style, MAX_REPLY_BYTES)),
    )


def for_chat(notes: Sequence[Note]) -> str:
    lines = _fitting([_named(note) for note in notes], MAX_CHAT_BYTES)
    return _block(
        lines,
        "The user wrote these notes for you to remember. You know them just like the earlier chats.",
    )


def _named(note: Note) -> str:
    return f"About {note.person}: {note.text}" if note.kind is NoteKind.PERSON else note.text


def _fitting(lines: Sequence[str], max_bytes: int) -> list[str]:
    """The newest ones if there is no room for all, in their old order."""
    kept: list[str] = []
    for line in reversed(lines):
        max_bytes -= len(line.encode()) + 3
        if max_bytes < 0:
            break
        kept.insert(0, line)
    return kept


def _block(lines: Sequence[str], about_them: str, mark: str = "- ") -> str:
    if not lines:
        return ""
    listed = "\n".join(f"{mark}{_ANY_TAG.sub('[removed]', line)}" for line in lines)
    return f"{about_them}\n<{_TAG}>\n{listed}\n</{_TAG}>"


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", text.casefold()))


def _telling_words(text: str) -> set[str]:
    """Also short ones in capital letters, such as the name of an illness."""
    capitals = {word.casefold() for word in re.findall(r"\b[A-Z]{2,}\b", text)}
    return capitals | {w for w in _words(text) - _COMMON if len(w) >= MIN_TELLING_WORD}


def _tidy(text: str) -> str:
    """On one line, without invisible characters."""
    shown = "".join(char if char.isprintable() else " " for char in visible(text))
    return " ".join(shown.split())
