"""What the user thinks of something that the AI made. Can quote an email, so it is personal data."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Verdict(StrEnum):
    # Of a mail
    IMPORTANT = "important"
    NOT_IMPORTANT = "not_important"
    # Of a summary
    GOOD = "good"
    TOO_LONG = "too_long"
    TOO_SHORT = "too_short"
    WRONG = "wrong"
    # Of a reply draft, when the user copies it
    KEPT = "kept"
    EDITED = "edited"


MAIL_VERDICTS = frozenset({Verdict.IMPORTANT, Verdict.NOT_IMPORTANT})
SUMMARY_VERDICTS = frozenset({Verdict.GOOD, Verdict.TOO_LONG, Verdict.TOO_SHORT, Verdict.WRONG})
REPLY_VERDICTS = frozenset({Verdict.KEPT, Verdict.EDITED})


class Feedback(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    verdict: Verdict
    email_id: str
    sender: str = Field(repr=False)
    """Only the address."""
    subject: str = Field(repr=False)
    ai_text: str = Field(default="", repr=False)
    """The summary or the draft. Empty for a mail."""
    user_text: str = Field(default="", repr=False)
    """The draft as the user copied it."""
    model: str
    created_at: datetime
