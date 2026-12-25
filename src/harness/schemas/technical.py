"""The technical mode of the home page, and the options that only it shows."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, field_validator

CONTEXT_CHOICES = (8192, 16384, 32768)
"""Tokens. Less than the first does not leave the agents enough room for the mail."""


class TechnicalSettings(BaseModel):
    # `ignore`: an older harness can still read what a newer one saved.
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)

    on: bool = False
    """The simple mode shows none of the options below, so they only count while this is on."""
    think: bool | None = None
    """None is as in `.env`, here and below."""
    num_ctx: int | None = None

    @field_validator("num_ctx")
    @classmethod
    def _known_length(cls, value: int | None) -> int | None:
        if value is not None and value not in CONTEXT_CHOICES:
            raise ValueError("not one of the choices")
        return value
