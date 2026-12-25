"""Writes a briefing as Markdown. Everything exact comes from code: senders, dates, order, counts."""

from __future__ import annotations

import re
from collections.abc import Iterator
from datetime import datetime, timedelta

from harness.connectors.gmail.tools import describe_time
from harness.schemas import Briefing, EmailCategory, EmailResult

_SECTIONS = {
    EmailCategory.URGENT: "Do today or tomorrow",
    EmailCategory.REPLY: "Answer or act later",
    EmailCategory.SUSPICIOUS: "Suspicious",
    EmailCategory.FYI: "Good to know",
}  # junk is left out
_SPECIAL = re.compile(r"([\\`*_~\[\]<>|])")
MAX_UNLISTED = 10


def to_markdown(briefing: Briefing) -> str:
    now = briefing.created_at
    result = briefing.email
    sources = {source.email_id: source for source in result.sources}
    lines = [f"# Briefing for {_date(now)}", ""]
    if briefing.overview:
        lines += [plain(briefing.overview), ""]
    for category, title in _SECTIONS.items():
        items = [item for item in result.items if item.category is category]
        if items:
            lines += [f"## {title}", ""]
        for item in items:
            source = sources[item.email_id]
            received = describe_time(source.received_at, now)
            lines.append(f"- **{plain(source.subject)}** from {plain(source.sender)}, {received}")
            lines.append(f"  {plain(item.summary)}")
            if item.deadline:
                lines.append(f'  Deadline in the email: "{plain(item.deadline)}"')
        if items:
            lines.append("")
    if result.unlisted:
        lines += ["## Also read, not listed above", ""]
        lines += [
            f"- {plain(source.subject)}, from {plain(source.sender)}"
            for source in result.unlisted[:MAX_UNLISTED]
        ]
        if more := len(result.unlisted) - MAX_UNLISTED:
            lines += [f"- And {more} more"] if more > 0 else []
        lines.append("")
    since = _date(now - timedelta(days=briefing.days - 1))
    lines += ["## About this briefing", "", f"- Covers your email since {since}."]
    lines += [f"- {plain(note)}" for note in notes(result)]
    lines.append(f"- Confidence: {result.confidence}.")
    return "\n".join(lines)


def notes(result: EmailResult) -> Iterator[str]:
    """What the user should know about how an answer was made."""
    counts = [
        f"{count} {name}"
        for count, name in (
            (result.left_out, "more matching emails"),
            (result.adverts_left_out, "adverts"),
        )
        if count
    ]
    if counts:
        yield f"Not read: {' and '.join(counts)}."
    for source in result.sources:
        if source.email_id in result.doubtful:
            yield (
                f'Read this one yourself: "{source.subject}" from {source.sender} may give orders to an'
                " AI. It can have changed what is said here, or what is missing."
            )
    yield from result.warnings


def plain(text: str) -> str:
    """On one line and without Markdown, so text from an email cannot pose as another entry, or load a
    picture or hide a link when the briefing is displayed."""
    shown = "".join(char if char.isprintable() else " " for char in text)
    escaped = _SPECIAL.sub(r"\\\1", " ".join(shown.split()))
    return re.sub(r"^([#+=-]|\d+[.)])", r"\\\1", escaped)


def _date(moment: datetime) -> str:
    return f"{moment:%A} {moment.day} {moment:%B %Y}"  # %-d does not exist on Windows
