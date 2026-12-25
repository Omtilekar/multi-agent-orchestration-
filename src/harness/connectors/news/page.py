"""Turns feeds and web pages into plain text. Everything here is untrusted input."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from xml.etree import ElementTree
from xml.parsers import expat

from harness.connectors.news.web import PageError


@dataclass(frozen=True)
class Entry:
    title: str
    url: str
    published_at: datetime
    text: str


def parse_feed(raw: bytes) -> list[Entry]:
    """The entries of an RSS or Atom feed. Those without a title, address or date are left out."""
    try:
        check = expat.ParserCreate()
        check.StartDoctypeDeclHandler = _refuse_doctype
        check.Parse(raw, True)
        root = ElementTree.fromstring(raw)  # noqa: S314  (without a document type it is harmless)
    except (expat.ExpatError, ElementTree.ParseError, ValueError, LookupError):
        raise PageError("not a feed") from None
    entries = (_entry(node) for node in root.iter() if _name(node) in ("item", "entry"))
    return [entry for entry in entries if entry]


def _refuse_doctype(*_: object) -> None:
    """Feeds do not need one, and it can define entities that grow without end."""
    raise ValueError("document type")


def _name(node: ElementTree.Element) -> str:
    return node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""


# Only these: a title can be about <think> tags, or say that x<y.
_FORMATTING = re.compile(r"</?(?:a|b|code|em|i|span|strong|sub|sup)(?:\s[^<>]*)?>", re.IGNORECASE)


def _entry(node: ElementTree.Element) -> Entry | None:
    found: dict[str, str] = {}
    for child in node:
        name, text = _name(child), "".join(child.itertext()).strip()
        if name == "link" and child.get("href"):
            if child.get("rel", "alternate") != "alternate":
                continue
            text = str(child.get("href")).strip()
        if text:
            found.setdefault(name, text)
    title = " ".join(_FORMATTING.sub("", unescape(found.get("title", ""))).split())
    published = _date(
        next((found[n] for n in ("pubDate", "published", "date", "updated") if n in found), "")
    )
    if not title or not published or not found.get("link"):
        return None
    texts = [plain_text(found.get(n, "")) for n in ("encoded", "content", "description", "summary")]
    return Entry(title, found["link"], published, max(texts, key=len))


def _date(text: str) -> datetime | None:
    for parse in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            moment = parse(text)
            return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)
        except (ValueError, OverflowError):
            continue
    return None


_PROSE = frozenset({"p", "h2", "h3", "h4", "li", "blockquote", "pre"})
_BLOCKS = _PROSE | {"h1", "div", "ul", "ol", "main", "section", "header", "table", "tr", "td"}
_MAX_DEPTH = 200  # a page nested deeper than this is not worth the time
# Never part of the story. All of these must be closed, so they cannot hide the rest of a page.
_SKIPPED = frozenset(
    {
        "script",
        "style",
        "noscript",
        "template",
        "nav",
        "aside",
        "footer",
        "form",
        "figure",
        "button",
    }
)
_MIN_ARTICLE_CHARS = 400


_Piece = tuple[str, bool]
"""Some text, and whether it is in a link."""


@dataclass
class _Text(HTMLParser):
    """Collects the prose of each outermost <article>, and of the page as a whole."""

    everything: bool = False
    """Also take text that is not in a paragraph, heading or list."""
    page: list[_Piece] = field(default_factory=list)
    articles: list[list[_Piece]] = field(default_factory=list)

    def __post_init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skipping = ""
        self._skip_depth = 0
        self._article_depth = 0
        self._in_link = False
        self._open: list[str] = []
        """The blocks around the current text, innermost last."""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._skipping:
            self._skip_depth += tag == self._skipping
        elif tag in _SKIPPED:
            self._skipping, self._skip_depth = tag, 1
        elif tag == "a":
            self._in_link = True
        elif tag == "article":
            if not self._article_depth:
                self.articles.append([])
            self._article_depth += 1
        elif tag in _BLOCKS:
            self._add("\n")
            left_open = tag in ("p", "li") and self._open[-1:] == [tag]  # it ends the one before
            if not left_open and len(self._open) < _MAX_DEPTH:
                self._open.append(tag)
        elif tag == "br":
            self._add("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in (*_BLOCKS, "br") and not self._skipping:
            self._add("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._skipping:
            self._skip_depth -= tag == self._skipping
            if not self._skip_depth:
                self._skipping = ""
        elif tag == "a":
            self._in_link = False
        elif tag == "article":
            self._article_depth = max(0, self._article_depth - 1)
        elif tag in _BLOCKS:
            self._add("\n")
            if tag in self._open:  # also ends the blocks inside it that were left open
                del self._open[len(self._open) - 1 - self._open[::-1].index(tag) :]

    def handle_data(self, data: str) -> None:
        in_prose = bool(self._open) and self._open[-1] in _PROSE
        if (in_prose or self.everything) and not self._skipping:
            self._add(data)

    def _add(self, text: str) -> None:
        piece = (text, self._in_link)
        self.page.append(piece)
        if self._article_depth:
            self.articles[-1].append(piece)


def article_text(raw: bytes) -> str:
    """The story on a web page, or an empty string if there is too little text to be one."""
    try:
        html = raw.decode()
    except UnicodeDecodeError:
        html = raw.decode("cp1252", errors="replace")
    parser = _Text()
    parser.feed(html)
    parser.close()
    # Teasers of other stories are often <article>s too, so take the longest.
    story = max((_prose(pieces) for pieces in parser.articles), key=len, default="")
    if len(story) < _MIN_ARTICLE_CHARS:
        story = _prose(parser.page)
    return story if len(story) >= _MIN_ARTICLE_CHARS else ""


def _prose(pieces: list[_Piece]) -> str:
    """Without lines that are only links: those are menus, author names and other stories."""
    lines: list[list[_Piece]] = [[]]
    for text, in_link in pieces:
        first, *others = text.split("\n")
        lines[-1].append((first, in_link))
        lines += [[(other, in_link)] for other in others]
    kept = (
        "".join(text for text, _ in line)
        for line in lines
        if any(text.strip() and not in_link for text, in_link in line)
    )
    return _tidy("\n".join(kept))


def plain_text(html: str) -> str:
    """Text of a snippet from a feed, which may or may not hold HTML."""
    if "<" not in html:
        return _tidy(unescape(html))
    parser = _Text(everything=True)
    parser.feed(html)
    parser.close()
    return _tidy("".join(text for text, _ in parser.page))


def _tidy(text: str) -> str:
    lines = (" ".join(line.split()) for line in text.splitlines())
    return re.sub(r"\n{2,}", "\n", "\n".join(lines)).strip()
