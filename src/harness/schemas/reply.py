"""Messages of the reply agent. A draft can quote an email, so it is shown and never stored."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, PositiveInt


class _ReplyModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class OutlineReport(_ReplyModel):
    """What the model reads out of the email, before it hears what the user wants to say."""

    questions: list[str] = Field(repr=False)
    greeting: str = Field(min_length=1, repr=False)
    thanks: str = Field(min_length=1, repr=False)
    closing: str = Field(min_length=1, repr=False)


class QuestionAnswer(_ReplyModel):
    question: PositiveInt
    words_of_idea: str | None = Field(repr=False)
    """Copied from what the user typed, so that code can check it. None if the user did not answer."""


class ReplyReport(_ReplyModel):
    """What the model must return for a rough idea, or for a change. The first two fields make it work out
    what the user said, and about whom, before it writes."""

    answers: list[QuestionAnswer]
    who: str | None = Field(repr=False)
    greeting: str = Field(repr=False)
    body: str = Field(min_length=1, repr=False)
    closing: str = Field(repr=False)


class ReplyDraft(_ReplyModel):
    text: str = Field(repr=False)
    has_gaps: bool = False
    """The user has to fill in something in [square brackets]."""
    open_questions: list[str] = Field(default=[], repr=False)
    """What the email asks and the draft may not answer."""
    cut: bool = False
    """The email was too long, so the model saw only its first part."""
    warnings: list[str] = []
    """For the user, in our own words: no email text."""
