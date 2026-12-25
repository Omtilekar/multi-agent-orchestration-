"""Public AI news, served by a local MCP server (`server.py`) and read through `open_news`."""

from __future__ import annotations

from harness.connectors.news.client import NewsClient, NewsError, open_news

__all__ = ["NewsClient", "NewsError", "open_news"]
