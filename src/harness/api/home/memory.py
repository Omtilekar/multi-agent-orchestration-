"""The Memory page: every note that the AI remembers, to add, change and delete. And its card on the Profile page."""

from __future__ import annotations

from collections.abc import Mapping

from harness.api.dashboard.html import Child, Markup, element, multiline
from harness.api.home.pages import Frame, title
from harness.memory import NoteBook
from harness.memory.notes import KEEP
from harness.schemas import MAX_NOTE_CHARS, MAX_PERSON_CHARS, Note, NoteKind

PATH = "/profile/memory"

_KINDS = {
    NoteKind.ME: "Me: what matters to me",
    NoteKind.PERSON: "Somebody I know",
    NoteKind.REPLIES: "How my replies should sound",
}
_HEADINGS = {
    NoteKind.ME: "About you",
    NoteKind.PERSON: "About people",
    NoteKind.REPLIES: "Your replies",
}
_USED = {
    NoteKind.ME: "Used to find the mail that matters to you.",
    NoteKind.PERSON: "Used only for mail from that person. With a name instead of an address, only to find their mail, because"
    " others can have the same name.",
    NoteKind.REPLIES: "Used for every reply draft.",
}
_DAYS = {0: "Until I delete it", 7: "For a week", 30: "For a month", 180: "For half a year"}


def read_note(form: Mapping[str, str]) -> tuple[str, NoteKind, str, int, int] | None:
    """Text, kind, person, days and ID. None if the form holds something that the page does not offer."""
    try:
        kind = NoteKind(form.get("kind", ""))
        days, note_id = int(form.get("days", "0")), int(form.get("id", "0"))
    except ValueError:
        return None
    if days not in (*_DAYS, KEEP) or not 0 <= note_id < 2**63:
        return None
    return form.get("text", ""), kind, form.get("person", ""), days, note_id


def memory_card(book: NoteBook) -> Markup:
    count = len(book.all())
    text = "Nothing yet. Tell the AI who is who, or what matters to you."
    if count:
        text = f"The AI remembers {count} {'note' if count == 1 else 'notes'}, only on this PC."
    if not book.on:
        text = "Switched off. Your notes are kept, but the AI does not see them."
    return element(
        "section",
        element("h2", "Memory"),
        element("p", text),
        element("a", "Open memory", href=PATH, class_="button"),
        class_="card this-app",
        id="memory",
    )


def memory_page(frame: Frame, note: str = "") -> str:
    book = frame.desk.notes
    notes, on = book.all(), book.on
    return frame.page(
        "Memory",
        element("a", "Back to Profile", href="/profile", class_="back"),
        title("What the AI remembers"),
        element("p", note, class_="note told", role="status") if note else None,
        element(
            "div",
            element("div", *_lists(frame, notes), class_="column"),
            element(
                "div",
                element(
                    "section",
                    element("h2", "Add a note"),
                    _form(frame, None),
                    class_="card account",
                ),
                _switch_card(on, bool(notes)),
                class_="column",
            ),
            class_="profile",
        ),
    )


def _lists(frame: Frame, notes: list[Note]) -> list[Child]:
    if not notes:
        text = (
            'Nothing yet. Write a note such as "I work at the library on Fridays and look for a new flat", or open a mail'
            " and say who the sender is."
        )
        return [element("section", element("p", text), class_="card")]
    return [
        element(
            "section",
            element("h2", _HEADINGS[kind]),
            element("p", _USED[kind], class_="quiet"),
            *(_row(frame, note) for note in reversed(mine)),
            class_="card",
        )
        for kind in NoteKind
        if (mine := [note for note in notes if note.kind is kind])
    ]


def _row(frame: Frame, note: Note) -> Markup:
    details = [note.person] if note.person else []
    if note.from_mail:
        details.append("suggested by the AI from a mail, saved by you")
    if note.until:
        until = note.until.astimezone(frame.now.tzinfo)
        details.append(f"until {until:%B} {until.day}")
    small = ", ".join(details)
    if not note.person:  # an address stays as it is
        small = small[:1].upper() + small[1:]
    return element(
        "div",
        element("p", note.text),
        element("small", small) if small else None,
        element("details", element("summary", "Change or delete"), _form(frame, note)),
        class_="remembered",
    )


def _form(frame: Frame, note: Note | None) -> Markup:
    own = f"-{note.id}" if note else ""
    days = {KEEP: "Leave as it is", **_DAYS} if note and note.until else _DAYS
    return element(
        "form",
        element("input", type="hidden", name="id", value=note.id) if note else None,
        element("label", "What should the AI remember?", for_=f"text{own}"),
        element(
            "textarea",
            multiline(note.text if note else ""),
            id=f"text{own}",
            name="text",
            rows=3,
            maxlength=MAX_NOTE_CHARS,
            required="",
            autocomplete="off",
            spellcheck="false",  # some browsers send the text away to check it
        ),
        element("label", "What is it about?", for_=f"kind{own}"),
        _select(f"kind{own}", "kind", _KINDS, note.kind if note else NoteKind.ME),
        element("label", "Who? Only for somebody you know", for_=f"person{own}"),
        element(
            "input",
            id=f"person{own}",
            name="person",
            value=note.person if note and note.person else None,
            maxlength=MAX_PERSON_CHARS,
            placeholder="Their email address, or their name",
            autocomplete="off",
            spellcheck="false",
        ),
        element("label", "How long?", for_=f"days{own}"),
        _select(f"days{own}", "days", days, KEEP if note and note.until else 0),
        element(
            "div",
            element("button", "Save", type="submit", class_="primary"),
            element(
                "button", "Delete", type="submit", formaction=f"{PATH}/delete", formnovalidate=""
            )
            if note
            else None,
            class_="end",
        ),
        method="post",
        action=f"{PATH}/save",
        class_="settings",
    )


def _select[T](own_id: str, name: str, choices: Mapping[T, str], now: T) -> Markup:
    return element(
        "select",
        *(
            element("option", text, value=str(value), selected="" if value == now else None)
            for value, text in choices.items()
        ),
        id=own_id,
        name=name,
    )


def _switch_card(on: bool, has_notes: bool) -> Markup:
    return element(
        "section",
        element("h2", "Your say"),
        element(
            "p",
            "Only you put something in here. The AI can suggest a note when you ask for one in an open mail, and you"
            " decide whether it is saved. Everything stays on this PC.",
        ),
        element(
            "form",
            element(
                "p",
                "The AI uses your notes."
                if on
                else "Switched off: the AI does not see your notes.",
            ),
            None if on else element("input", type="hidden", name="on", value="on"),
            element("button", "Switch memory off" if on else "Switch memory on", type="submit"),
            method="post",
            action=f"{PATH}/switch",
        ),
        element(
            "details",
            element("summary", "Delete all notes"),
            element(
                "p",
                "Answers in the chat of the terminal can have repeated a note. Delete what is saved, in Profile,"
                " deletes those too.",
                class_="quiet",
            ),
            element(
                "form",
                element("button", "Delete all for good", type="submit"),
                method="post",
                action=f"{PATH}/forget",
            ),
        )
        if has_notes
        else None,
        class_="card this-app",
    )
