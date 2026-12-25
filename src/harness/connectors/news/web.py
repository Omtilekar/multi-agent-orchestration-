"""The only place that talks to the news sites. It sends plain GET requests that say nothing about the user."""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from harness.connectors.news.sources import Source

_TIMEOUT_S = 10  # without any data
_DEADLINE_S = 20  # for the whole answer
_MAX_BYTES = 5_000_000
_CHUNK = 65_536
_HEADERS = {"User-Agent": "local-harness/0.0.1 (personal news reader)", "Accept": "*/*"}

_HOST = re.compile(r"[a-z0-9.-]+")
_ODD = re.compile(r"[\\\s]")  # a browser reads a backslash as a slash, so it could go elsewhere

Fetch = Callable[[str, Source], bytes]


class PageError(Exception):
    """A page or feed could not be read. Holds no text from the site."""


def is_allowed(url: str, source: Source) -> bool:
    """An ordinary https address on one of the source's own sites."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        return False
    if not _HOST.fullmatch(host) or _ODD.search(url):
        return False
    if parts.scheme != "https" or port not in (None, 443) or "@" in parts.netloc:
        return False
    return any(host == site or host.endswith(f".{site}") for site in source.hosts)


class _SameSiteRedirects(HTTPRedirectHandler):
    def __init__(self, source: Source) -> None:
        self._source = source

    def redirect_request(
        self, req: Request, fp: Any, code: int, msg: str, headers: Any, newurl: str
    ) -> Request | None:
        if not is_allowed(newurl, self._source):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url: str, source: Source) -> bytes:
    if not is_allowed(url, source):
        raise PageError("address not allowed")
    request = Request(url, headers=_HEADERS, method="GET")  # noqa: S310  (https only, checked above)
    give_up_at = time.monotonic() + _DEADLINE_S
    body = bytearray()
    try:
        with build_opener(_SameSiteRedirects(source)).open(request, timeout=_TIMEOUT_S) as reply:
            while chunk := reply.read1(_CHUNK):
                body += chunk
                if len(body) > _MAX_BYTES or time.monotonic() > give_up_at:
                    raise PageError("too large or too slow")
    except (OSError, HTTPException, ValueError) as error:  # URLError and timeouts are OSErrors
        raise PageError(type(error).__name__) from None
    return bytes(body)


def fetch_from_folder(folder: Path) -> Fetch:
    """Made-up news: `<source id>.xml` is a feed, `<last part of the address>.html` an article.

    `HOURS_AGO_5` in a file becomes the date and time of five hours ago, so the news stays new.
    """

    def date(match: re.Match[bytes]) -> bytes:
        return format_datetime(datetime.now(UTC) - timedelta(hours=int(match[1]))).encode()

    def read(url: str, source: Source) -> bytes:
        name = (
            f"{source.id}.xml"
            if url == source.feed
            else f"{Path(urlsplit(url).path.rstrip('/')).name}.html"
        )
        try:
            return re.sub(rb"HOURS_AGO_(\d+)", date, (folder / name).read_bytes())
        except OSError as error:
            raise PageError(type(error).__name__) from None

    return read
