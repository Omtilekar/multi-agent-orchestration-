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


class PlanStep(_PlanModel):
    agent: Specialist
    question: str = Field(
        min_length=1,
        max_length=MAX_GOAL_CHARS,
        description="The part of the user's question for this agent, in the user's words, with every "
        "name and time in it.",
        repr=False,
    )


class PlanReport(_PlanModel):
    """What the planner model must return."""

    steps: list[PlanStep] = Field(
        description="The agents that are needed. Empty if no agent can help."
    )
    not_covered: str | None = Field(
        default=None,
        description="The part of the question that no agent can answer, in a few words. Usually null.",
        repr=False,
    )


class Plan(_PlanModel):
    """A checked plan, with at most one step per agent."""

    steps: list[PlanStep]
    not_covered: str | None = Field(default=None, repr=False)
    fallback: bool = False
    """The planner gave no usable plan, so the question goes to the email agent."""

    @property
    def agents(self) -> set[Specialist]:
        return {step.agent for step in self.steps}
