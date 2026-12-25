"""The companies that the user can choose from, and what each does with a text that it gets.

The lines on data were checked in the terms of each company on 2026-12-25 (links in docs/outside-ai.md). Check them again
when a provider or model is changed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class Provider:
    id: str
    name: str
    data: str
    """What it does with the text, in one line for the user."""
    key_page: str
    base: str
    """Where requests go. Nothing else can be reached."""
    models: tuple[str, ...]
    """The first one that the key can use is taken."""
    options: Mapping[str, Any] = field(default_factory=dict)
    """Added to each request."""
    key_starts: tuple[str, ...] = ()
    """How its keys start, if that tells them from those of the others. Such a key is not sent to another company."""
    other_starts: bool = False
    """It also has keys that start in no special way."""
    key_check: str = "models"
    """An address that refuses a wrong key."""
    speaks_claude: bool = False
    """Anthropic's own format. All others take the one of OpenAI."""


PROVIDERS = (
    Provider(
        "claude",
        "Claude",
        "Does not train on it. Deletes it within 30 days.",
        "https://platform.claude.com/settings/keys",
        "https://api.anthropic.com/v1/",
        ("claude-opus-5-6",),
        # Its thinking counts too, so the limit is far above the length of a summary.
        {"max_tokens": 16_000, "output_config": {"effort": "low"}},
        key_starts=("sk-ant-",),
        key_check="models?limit=1000",
        speaks_claude=True,
    ),
    Provider(
        "openai",
        "OpenAI",
        "Does not train on it. Keeps it for up to 30 days.",
        "https://platform.openai.com/api-keys",
        "https://api.openai.com/v1/",
        ("gpt-6-luna",),
        {"max_completion_tokens": 8000, "store": False},
        key_starts=("sk-proj-", "sk-svcacct-", "sk-admin-"),
        other_starts=True,
    ),
    Provider(
        "gemini",
        "Gemini",
        "Free use: Google trains on it, and people may read it. Paid use: no training, kept for 55 days.",
        "https://aistudio.google.com/apikey",
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        ("gemini-3.8-flash", "gemini-3.6-flash"),
        key_starts=("AIza", "AQ."),
    ),
    Provider(
        "mistral",
        "Mistral",
        "May train on it, until you switch that off in its Admin panel under Privacy.",
        "https://console.mistral.ai/api-keys",
        "https://api.mistral.ai/v1/",
        ("mistral-small-latest", "mistral-small-2603"),
        {"max_tokens": 2000},
    ),
    Provider(
        "grok",
        "Grok",
        "Does not train on it without your permission. Keeps it for 30 days.",
        "https://console.x.ai",
        "https://api.x.ai/v1/",
        ("grok-4.7",),
        {"max_completion_tokens": 8000},
        key_starts=("xai-",),
    ),
    Provider(
        "deepseek",
        "DeepSeek",
        "Does not promise not to train on it. Stores data in China.",
        "https://platform.deepseek.com/api_keys",
        "https://api.deepseek.com/",
        ("deepseek-flash", "deepseek-v4-pro"),
        {"max_tokens": 2000, "thinking": {"type": "disabled"}},
    ),
    Provider(
        "openrouter",
        "OpenRouter",
        "Passes it on to another company. This app allows only those that do not collect it.",
        "https://openrouter.ai/settings/keys",
        "https://openrouter.ai/api/v1/",
        ("openai/gpt-6-luna", "mistralai/mistral-small-2603"),
        {"max_tokens": 8000, "provider": {"data_collection": "deny"}},
        key_starts=("sk-or-",),
        key_check="key",  # its list of models needs no key
    ),
)


def find_provider(own_id: str) -> Provider | None:
    return next((provider for provider in PROVIDERS if provider.id == own_id), None)
