"""Messages of the reply agent. A draft can quote an email, so it is shown and never stored."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class _ReplyModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ReplyReport(_ReplyModel):
    """What the model must return."""

    text: str = Field(
        min_length=1,
        description="The whole reply, from the greeting to the closing, without a subject line.",
        repr=False,
    )


class ReplyDraft(_ReplyModel):
    text: str = Field(repr=False)
    has_gaps: bool = False
    """The user has to fill in something in [square brackets]."""
    cut: bool = False
    """The email was too long, so the model saw only its first part."""
    warnings: list[str] = []
    """For the user, in our own words: no email text."""
