"""What the chat remembers. Answers can quote emails and Slack messages, so treat all of it as personal data."""

from __future__ import annotations

from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from harness.schemas.task import MAX_GOAL_CHARS


class _ChatModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class ChatTurn(_ChatModel):
    """One question and its answers, each kept apart by the agent that gave it: only `news` may ever be
    shown to the news agent."""

    id: str = Field(default_factory=lambda: uuid4().hex)
    session_id: str
    run_id: str
    asked_at: AwareDatetime
    made_up: bool
    """From `--fake`. Such turns are never mixed with real ones."""
    question: str = Field(min_length=1, max_length=MAX_GOAL_CHARS, repr=False)
    email: str | None = Field(default=None, repr=False)
    slack: str | None = Field(default=None, repr=False)
    news: str | None = Field(default=None, repr=False)
    """Only the part of the question that the news agent got, and what it found on public sites."""
    chat: str | None = Field(default=None, repr=False)
    """From the chat agent, which looks nothing up."""


class ChatContext(_ChatModel):
    """What a new question may refer to."""

    recent: list[ChatTurn] = []
    """The last turns of this chat, oldest first. For the first question of a chat that points back to
    something, the last turns of the chat before."""
    recalled: list[ChatTurn] = []
    """Older turns that resemble the question, the best first."""
    notes: str = Field(default="", repr=False)
    """What the user wants the AI to remember, as a block for a prompt. For the chat agent only, which looks nothing up."""


class ChatReport(_ChatModel):
    """What the chat model must return."""

    answer: str = Field(
        min_length=1, description="The answer to the user, in one to four sentences.", repr=False
    )
    look_in_email: bool
    """The answer may be in the user's email. The prompt explains when."""


class ChatAnswer(_ChatModel):
    answer: str = Field(repr=False)
    look_in_email: bool = False
    new_number: bool
    """The answer has a number that neither the user nor an earlier answer gave."""
