"""Messages of the reply agent. A draft can quote an email, so it is shown, and stored only as part of a `Feedback`, if the user copies it."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _ReplyModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class OutlineReport(_ReplyModel):
    """What the model reads out of the email, before it hears what the user wants to say."""

    questions: list[str] = Field(repr=False)
    greeting: str = Field(min_length=1, repr=False)
    thanks: str = Field(min_length=1, repr=False)
    closing: str = Field(min_length=1, repr=False)


class ReplySentence(_ReplyModel):
    words_of_idea: str = Field(repr=False)
    """Copied from what the user typed. Code drops a sentence without them: the model made it up."""
    sentence: str = Field(min_length=1, repr=False)


class ReplyReport(_ReplyModel):
    """What the model must return for a rough idea."""

    who: str | None = Field(repr=False)
    """Makes the model work out who "he", "she" or "they" is, before it writes."""
    how: str | None = Field(repr=False)
    """Words of the idea about the writing itself, such as its language."""
    greeting: str = Field(repr=False)
    sentences: list[ReplySentence] = Field(min_length=1)
    closing: str = Field(repr=False)


class ChangeReport(_ReplyModel):
    """What the model must return when the user wants a change."""

    text: str = Field(min_length=1, repr=False)


class ReplyDraft(_ReplyModel):
    text: str = Field(repr=False)
    has_gaps: bool = False
    """The user has to fill in something in [square brackets]."""
    questions: list[str] = Field(default=[], repr=False)
    """What the email asks, so that the user can see what the draft leaves open."""
    missing: list[str] = Field(default=[], repr=False)
    """Words of the rough idea that no sentence of the draft claims to say."""
    cut: bool = False
    """The email was too long, so the model saw only its first part."""
    warnings: list[str] = []
    """For the user, in our own words: no email text."""
