"""What the user can send, after they have seen all of it."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_REPLY_CHARS = 10_000
ADDRESS = (
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$"
)
"""One plain address. Not one with other letters, which can look like a different one."""


class NewReply(BaseModel):
    """A reply to one email, exactly as it goes out. It cannot change after the user has seen it."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    email_id: str
    """Of the email that it answers."""
    to: str = Field(pattern=ADDRESS, max_length=254, repr=False)
    subject: str = Field(min_length=1, repr=False)
    text: str = Field(min_length=1, max_length=MAX_REPLY_CHARS, repr=False)
    thread_id: str = ""
    """Of the conversation in Gmail, which belongs to one mailbox."""
    message_ids: tuple[str, ...] = Field(default=(), repr=False)
    """Of the conversation, for other mail programs. The email that it answers comes last."""

    @field_validator("subject")
    @classmethod
    def _one_line(cls, subject: str) -> str:
        if not subject.isprintable():
            raise ValueError("a subject is one line")
        return subject
