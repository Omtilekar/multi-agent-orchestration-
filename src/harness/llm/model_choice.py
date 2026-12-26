"""Which model an agent uses: a small one for easy work, if the user has one, and the main model for the rest."""

from __future__ import annotations

from harness.llm.settings import LlmSettings

EASY = frozenset({"planner", "meetings", "news"})
"""Agents that only pick from what code offers them: a topic or numbers. A wrong pick is their worst case. The agents
"alike" and "relevance" do so too, but every small model that we tried got more of the notes wrong (docs/model-choice.md).

Never add one that writes about a mail or a message, or that has a tool. A small model follows hidden orders in a mail
more often (docs/local-inference.md)."""


def settings_for(agent: str, settings: LlmSettings) -> LlmSettings:
    """The same `settings` if the main model does this work."""
    small = settings.small_model
    if small is None or small == settings.model or agent not in EASY:
        return settings
    return settings.model_copy(update={"model": small})
