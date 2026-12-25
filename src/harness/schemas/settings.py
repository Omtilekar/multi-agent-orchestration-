"""What the user chose on the Profile page of the home page."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

UPDATE_CHOICES = (15, 30, 60, 180, 360, 0)
"""Minutes. 0 is only when the user asks for it."""
DAY_CHOICES = (1, 3, 7)
MAX_PEOPLE = 50
MAX_PERSON_CHARS = 100


class Card(StrEnum):
    """What the home page can show. The value is also the address of its page."""

    MAILS = "mails"
    NEWS = "news"
    GITHUB = "github"
    SLACK = "slack"
    CALENDAR = "calendar"


class Theme(StrEnum):
    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"
    """As Windows is set."""


class Tone(StrEnum):
    """Of a reply draft."""

    AS_EMAIL = "as_email"
    FORMAL = "formal"
    FRIENDLY = "friendly"


class HomeSettings(BaseModel):
    # `ignore`: an older harness can still read what a newer one saved.
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)

    name: str = Field(default="", max_length=40, repr=False)
    """For the greeting. Empty is fine."""
    update_every_minutes: int = 60
    days: int = 3
    """Of mail and Slack. 1 is today only."""
    cards: tuple[Card, ...] = tuple(Card)
    """In the order of the page."""
    known_cards: tuple[Card, ...] = (Card.MAILS, Card.NEWS, Card.GITHUB, Card.SLACK)
    """All that the user could choose from. Settings from before this field had these four."""

    theme: Theme = Theme.LIGHT
    tone: Tone = Tone.AS_EMAIL
    important_people: tuple[str, ...] = Field(default=(), max_length=MAX_PEOPLE, repr=False)
    """Names, addresses, or an @ with the end of an address."""
    learn: bool = True
    """Keep what the user corrects, and use it for the next answers."""
    notify_mail: bool = True
    notify_slack: bool = True
    quiet_from: int = Field(default=22, ge=0, le=23)
    """Full hours without pop-ups. The same as `quiet_to` means that there are none."""
    quiet_to: int = Field(default=7, ge=0, le=23)

    def with_new_cards(self) -> HomeSettings:
        """Cards that did not exist when the user chose are switched on."""
        new = [card for card in Card if card not in self.known_cards]
        return self.model_copy(
            update={"cards": (*self.cards, *new), "known_cards": tuple(Card)} if new else {}
        )

    @field_validator("update_every_minutes")
    @classmethod
    def _known_minutes(cls, value: int) -> int:
        if value not in UPDATE_CHOICES:
            raise ValueError("not one of the choices")
        return value

    @field_validator("important_people")
    @classmethod
    def _short_people(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if any(not 0 < len(person) <= MAX_PERSON_CHARS for person in value):
            raise ValueError("too long or empty")
        return value

    @field_validator("days")
    @classmethod
    def _known_days(cls, value: int) -> int:
        if value not in DAY_CHOICES:
            raise ValueError("not one of the choices")
        return value
