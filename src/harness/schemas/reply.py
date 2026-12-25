"""Messages of the reply agent. A draft can quote an email, so it is shown and never stored."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _ReplyModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ReplyReport(_ReplyModel):
    """What the model must return for a rough idea, or for a change."""

    # First, so that the model has found the open questions when it writes the reply.
    open_questions: list[str] = Field(
        description="What the email asks the user, or wants from the user, and the rough idea does not"
        " answer. Empty if the rough idea answers it all.",
        repr=False,
    )
    text: str = Field(
        min_length=1,
        description="The whole reply, from the greeting to the closing, without a subject line.",
        repr=False,
    )


class OutlineReport(_ReplyModel):
    """What the model must return without a rough idea. Code puts the reply together from it, because a
    small model answers the questions, or asks them back, instead of leaving a gap."""

    questions: list[str] = Field(repr=False)
    greeting: str = Field(min_length=1, repr=False)
    thanks: str = Field(min_length=1, repr=False)
    closing: str = Field(min_length=1, repr=False)


class ReplyDraft(_ReplyModel):
    text: str = Field(repr=False)
    has_gaps: bool = False
    """The user has to fill in something in [square brackets]."""
    open_questions: list[str] = Field(default=[], repr=False)
    """What the email asks and the draft may not answer. Written by the model."""
    cut: bool = False
    """The email was too long, so the model saw only its first part."""
    warnings: list[str] = []
    """For the user, in our own words: no email text."""
