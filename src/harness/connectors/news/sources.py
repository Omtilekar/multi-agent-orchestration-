"""The news sites. Nothing else on the internet can be reached by the news connector."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    feed: str
    hosts: tuple[str, ...]
    """Where its feed, its articles and their redirects may be. Subdomains count too."""


SOURCES = (
    Source(
        "techcrunch",
        "TechCrunch",
        "https://techcrunch.com/category/artificial-intelligence/feed/",
        ("techcrunch.com",),
    ),
    Source(
        "verge",
        "The Verge",
        "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml",
        ("theverge.com",),
    ),
    Source("ars", "Ars Technica", "https://arstechnica.com/ai/feed/", ("arstechnica.com",)),
    Source("decoder", "The Decoder", "https://the-decoder.com/feed/", ("the-decoder.com",)),
    Source(
        "mittr",
        "MIT Technology Review",
        "https://www.technologyreview.com/topic/artificial-intelligence/feed",
        ("technologyreview.com",),
    ),
    Source("openai", "OpenAI", "https://openai.com/news/rss.xml", ("openai.com",)),
    Source(
        "deepmind",
        "Google DeepMind",
        "https://deepmind.google/blog/rss.xml",
        ("deepmind.google", "blog.google"),
    ),
    Source(
        "huggingface",
        "Hugging Face",
        "https://huggingface.co/blog/feed.xml",
        ("huggingface.co",),
    ),
)
