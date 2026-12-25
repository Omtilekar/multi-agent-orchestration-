"""Messages of the news connector and the news agent. All text in them comes from public websites."""

from __future__ import annotations

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, NonNegativeInt, PositiveInt


class _NewsModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)


class Headline(_NewsModel):
    id: str
    title: str
    source: str
    """Name of the site, from our own list."""
    url: str
    published_at: AwareDatetime


class HeadlineList(_NewsModel):
    headlines: list[Headline]
    """Newest first."""
    failed_sources: list[str]
    """Names of the sites that could not be read."""


class Article(_NewsModel):
    headline: Headline
    text: str
    """Empty if the site gave neither the article nor a description of it."""
    maybe_partial: bool
    """The text is short: it may be only a description, or the part before a paywall."""


class NewsReport(_NewsModel):
    """What the model must return."""

    summary: str = Field(
        min_length=1, description="What happened and why it matters, in two to four sentences."
    )
    points: list[str] = Field(
        description="Up to five key facts from the article, one short sentence each. May be empty."
    )


class NewsSummary(_NewsModel):
    headline: Headline
    summary: str
    points: list[str]
    maybe_partial: bool
    cut: bool
    """The article was longer than what the model saw."""
    made_by: str | None = None
    """The company whose AI wrote it. None is the model on this PC."""
    outside_problem: str | None = None
    """Why the AI of another company did not write it, although it is switched on."""
    notes: list[str] = []
    """What the checks found, for the user and in our own words."""


class NewsChoice(_NewsModel):
    """What the model must return when it looks for headlines that fit a question."""

    headlines: list[PositiveInt] = Field(
        description="Numbers of the headlines that fit the question, the best first. All of them if the "
        "user asks for the news in general. Empty if none fits."
    )
    summarize: list[PositiveInt] = Field(
        description="Numbers of one or two headlines whose article must be read to answer the question, "
        "such as when the user asks what a story is about. Empty if a list of headlines is enough."
    )


class NewsAnswer(_NewsModel):
    """What the news agent found for a question."""

    headlines: list[Headline]
    """The fitting ones that are not summarized."""
    summaries: list[NewsSummary]
    listed: NonNegativeInt
    """How many headlines there were to choose from."""
    failed_sources: list[str]
    warnings: list[str] = []
    """For the user, in our own words."""
