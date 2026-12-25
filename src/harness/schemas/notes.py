"""What the AI remembers about the user and their people. Only the user puts something in. Personal data."""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from harness.schemas.settings import MAX_PERSON_CHARS

MAX_NOTE_CHARS = 300


class NoteKind(StrEnum):
    """What a note is about decides which agents see it."""

    ME = "me"
    PERSON = "person"
    REPLIES = "replies"
    """How the user wants replies to be written."""


class _NoteModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Note(_NoteModel):
    id: int = 0
    """0 until it is saved."""
    text: str = Field(min_length=1, max_length=MAX_NOTE_CHARS, repr=False)
    kind: NoteKind
    person: str = Field(default="", max_length=MAX_PERSON_CHARS, repr=False)
    """A name, an address, or an @ with the end of an address, as for important people. Only for `PERSON`."""
    from_mail: bool = False
    """The AI suggested it from a mail, and the user saved it."""
    created_at: AwareDatetime
    until: AwareDatetime | None = None
    """None is until the user deletes it."""

    @model_validator(mode="after")
    def _person_fits(self) -> Self:
        if (self.kind is NoteKind.PERSON) != bool(self.person):
            raise ValueError("a person belongs to a note about a person, and to no other")
        return self


class NoteMeaning(StrEnum):
    MATTERS = "matters"
    GIVEN_UP = "given_up"
    NEITHER = "neither"


class SortedNote(_NoteModel):
    note: int = Field(description="The number of the note.")
    about: str = Field(repr=False, description="What the note is about, in at most eight words.")
    meaning: NoteMeaning


class SortedNotes(_NoteModel):
    """What the relevance agent must return for the notes, before it sees an email."""

    notes: list[SortedNote] = Field(description="One entry for each note.")


class Unconcerned(_NoteModel):
    email: int = Field(description="The number of the email.")
    topic: str = Field(repr=False, description="What it is about, in at most eight words.")
    note: int = Field(description="The number of the note that says the user does not care, or 0.")


class UnconcernedReport(_NoteModel):
    """What the relevance agent must return."""

    emails: list[Unconcerned] = Field(description="One entry for each email.")


class NoteReport(_NoteModel):
    """What the memory agent must return."""

    note: str = Field(repr=False)
    """Empty if the mail holds nothing worth remembering."""
