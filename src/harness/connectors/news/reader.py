"""Picks the headlines from all sources and reads single articles."""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from harness.connectors.news.page import Entry, article_text, parse_feed
from harness.connectors.news.sources import SOURCES, Source
from harness.connectors.news.web import Fetch, PageError, is_allowed
from harness.schemas import Article, Headline, HeadlineList

MAX_HEADLINES = 15
MAX_PER_SOURCE = 3  # some sites post many times a day
MAX_AGE = timedelta(days=7)
MAX_TITLE_CHARS = 200
MAX_TEXT_CHARS = 60_000
MIN_STORY_CHARS = 1200
"""Shorter text may be only a description from the feed, or what a site shows before its paywall."""


class UnknownArticleError(ValueError):
    def __init__(self) -> None:
        super().__init__("no such article: use an ID from list_headlines")


class NewsReader:
    """Articles can only be read by the ID of a listed headline, so a caller cannot make up addresses."""

    def __init__(self, fetch: Fetch, sources: tuple[Source, ...] = SOURCES) -> None:
        self._fetch = fetch
        self._sources = sources
        self._listed: dict[str, tuple[Headline, Entry, Source]] = {}

    def list_headlines(self) -> HeadlineList:
        now = datetime.now(UTC)
        with ThreadPoolExecutor(len(self._sources)) as pool:
            feeds = list(pool.map(self._read_feed, self._sources))
        found: dict[str, tuple[Headline, Entry, Source]] = {}
        for source, entries in zip(self._sources, feeds, strict=True):
            recent = sorted(
                (e for e in entries or [] if now - MAX_AGE <= e.published_at <= now),
                key=lambda entry: entry.published_at,
                reverse=True,
            )
            for entry in recent[:MAX_PER_SOURCE]:
                headline = Headline(
                    id=hashlib.sha256(entry.url.encode()).hexdigest()[:12],
                    title=entry.title[:MAX_TITLE_CHARS],
                    source=source.name,
                    url=entry.url,
                    published_at=entry.published_at,
                )
                found.setdefault(headline.id, (headline, entry, source))
        newest = sorted(found.values(), key=lambda item: item[0].published_at, reverse=True)
        newest = newest[:MAX_HEADLINES]
        self._listed.update({item[0].id: item for item in newest})
        return HeadlineList(
            headlines=[item[0] for item in newest],
            failed_sources=[
                source.name
                for source, entries in zip(self._sources, feeds, strict=True)
                if entries is None
            ],
        )

    def _read_feed(self, source: Source) -> list[Entry] | None:
        try:
            entries = parse_feed(self._fetch(source.feed, source))
        except PageError:
            return None
        return [entry for entry in entries if is_allowed(entry.url, source)]

    def read_article(self, article_id: str) -> Article:
        if article_id not in self._listed:
            raise UnknownArticleError
        headline, entry, source = self._listed[article_id]
        try:
            text = article_text(self._fetch(entry.url, source))
        except PageError:
            text = ""
        # Some feeds carry the whole article, and some pages show only a paywall or a menu.
        text = max(text, entry.text, key=len)
        return Article(
            headline=headline,
            text=text[:MAX_TEXT_CHARS],
            maybe_partial=len(text) < MIN_STORY_CHARS,
        )
