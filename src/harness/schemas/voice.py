"""What the harness says aloud."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Spoken(BaseModel):
    """An answer in words that can be read aloud. The page shows the same words."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    lines: list[str] = Field(min_length=1, repr=False)
    sources: list[str] = Field(default=[], repr=False)
    """Where it comes from, such as the sender and subject of each mail. Shown, but not read aloud."""
