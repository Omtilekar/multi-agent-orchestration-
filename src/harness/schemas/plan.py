"""Which agents work on a question. Everything here is made from the user's question alone."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from harness.schemas.task import MAX_GOAL_CHARS


class _PlanModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Specialist(StrEnum):
    """The agents that the planner can choose. The values are their names on the task board."""

    EMAIL = "email"
    NEWS = "news"
    SLACK = "slack"
    CHAT = "chat"
    """Only in a chat: gets the parts that no other agent can answer."""


class Topic(StrEnum):
    """Where the answer to a part of a question can be found."""

    INBOX = "inbox"
    AI_NEWS = "ai_news"
    OTHER = "other"
    """No agent can look it up. The model needs a name for this: without one it picks some agent, or
    leaves out a part that an agent could answer."""


class TopicWithSlack(StrEnum):
    """The choice for a question that may be about Slack."""

    INBOX = "inbox"
    AI_NEWS = "ai_news"
    SLACK = "slack"
    OTHER = "other"


class _Part(_PlanModel):
    # First, so that the model has written the part down when it sorts it.
    question: str = Field(
        min_length=1,
        max_length=MAX_GOAL_CHARS,
        description="One part of the question, in the user's words, with every name and time in it. "
        "The whole question if it asks for one thing.",
        repr=False,
    )


class PlanPart(_Part):
    topic: Topic


class PlanPartWithSlack(_Part):
    topic: TopicWithSlack


class PlanReport(_PlanModel):
    """What the planner model must return."""

    parts: list[PlanPart] = Field(min_length=1, max_length=6)


class PlanReportWithSlack(_PlanModel):
    """What the planner model must return for a question that may be about Slack."""

    parts: list[PlanPartWithSlack] = Field(min_length=1, max_length=6)


class PlanStep(_PlanModel):
    agent: Specialist
    question: str = Field(min_length=1, max_length=MAX_GOAL_CHARS, repr=False)


class Plan(_PlanModel):
    """A checked plan, with at most one step per agent."""

    steps: list[PlanStep]
    not_covered: str | None = Field(default=None, repr=False)
    """The parts of the question that no agent can answer."""
    fallback: bool = False
    """The planner gave no usable plan, so the question goes to the email agent."""

    @property
    def agents(self) -> set[Specialist]:
        return {step.agent for step in self.steps}
