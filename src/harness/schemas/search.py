"""Search by meaning: from what is indexed to the answer. Personal data."""

from __future__ import annotations

from enum import StrEnum

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    NonNegativeInt,
    PositiveInt,
)

from harness.schemas.email import Email


class _SearchModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class SearchSource(StrEnum):
    MAIL = "mail"
    SLACK = "slack"
    NOTE = "note"


class Document(_SearchModel):
    """One mail, one day of a Slack conversation, or one note. In memory only."""

    source: SearchSource
    id: str
    title: str = Field(default="", repr=False)
    author: str = Field(default="", repr=False)
    """Empty for Slack, where each line names its author, and for notes."""
    happened_at: AwareDatetime
    pieces: list[str] = Field(default=[], repr=False)
    """Empty if it must not be found, such as a mail with an order to an AI."""
    email: Email | None = None


class IndexedDocument(_SearchModel):
    """What the database keeps of a document: nothing of its text."""

    source: SearchSource
    id: str
    happened_at: AwareDatetime
    fingerprint: str
    passages: list[IndexedPassage]


class IndexedPassage(_SearchModel):
    vector: bytes = Field(repr=False)
    words: bytes = Field(repr=False)


class PassageKey(_SearchModel):
    source: SearchSource
    document_id: str
    number: NonNegativeInt


class FoundPassage(_SearchModel):
    source: SearchSource
    document_id: str
    title: str = Field(repr=False)
    author: str = Field(repr=False)
    happened_at: AwareDatetime
    text: str = Field(repr=False)
    email: Email | None = Field(default=None, repr=False)


class FoundPassages(_SearchModel):
    passages: list[FoundPassage]
    """The best first."""
    problems: list[str] = []
    """Names of the errors of sources that could not be read again."""


class PassageView(_SearchModel):
    """One passage as the model sees it."""

    number: PositiveInt
    kind: str
    when: str
    text: str = Field(repr=False)


class SearchReport(_SearchModel):
    """What the model must return."""

    # First, so that the model has chosen the passages when it writes the answer.
    sources: list[PositiveInt] = Field(
        description="The numbers of the texts that hold the answer. Empty if none does."
    )
    answer: str = Field(
        description="The answer in one to three sentences, only from those texts. Empty if none holds it.",
        repr=False,
    )


class SearchAnswer(_SearchModel):
    text: str = Field(repr=False)
    """Empty if the passages do not hold an answer."""
    used: list[NonNegativeInt] = []
    """Places in the list of the found passages."""
    doubtful: list[NonNegativeInt] = []
    """Places of passages that may give orders to an AI."""
    warnings: list[str] = []
    """For the user, in our own words."""


IndexedDocument.model_rebuild()
