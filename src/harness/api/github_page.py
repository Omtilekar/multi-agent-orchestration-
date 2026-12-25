"""Shows a GitHub update, as text for the terminal and as a page that is one file without scripts."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime

from harness.api.dashboard.html import Child, Markup, element
from harness.connectors.gmail.tools import describe_time
from harness.schemas import FailedRun, GitHubThread, GitHubUpdate

type Item = GitHubThread | FailedRun

_STYLE = """
:root { color-scheme: light dark; --text: #1c2330; --quiet: #5b6577; --line: #d9dee7; --page: #f6f7f9;
  --card: #fff; --link: #1f5fbf; --warn: #a33a1c; }
@media (prefers-color-scheme: dark) { :root { --text: #e6e9ef; --quiet: #9aa5b8; --line: #323a48;
  --page: #14181f; --card: #1c222c; --link: #8ab4f8; --warn: #f2a289; } }
body { margin: 0; background: var(--page); color: var(--text); font: 16px/1.5 "Segoe UI", system-ui, sans-serif; }
main { max-width: 46rem; margin: 0 auto; padding: 2.5rem 1.25rem 4rem; }
h1 { font-size: 1.75rem; line-height: 1.25; margin: 0; }
h2 { font-size: 1.05rem; margin: 2rem 0 .5rem; }
p { margin: .35rem 0; }
.quiet { color: var(--quiet); }
.problems { color: var(--warn); }
ul { list-style: none; margin: 0; padding: 0; background: var(--card); border: 1px solid var(--line);
  border-radius: 10px; }
li { padding: .7rem 1rem; overflow-wrap: anywhere; }
li + li { border-top: 1px solid var(--line); }
li small { display: block; color: var(--quiet); font-size: .85rem; }
a { color: var(--link); text-decoration: none; }
a:hover, a:focus-visible { text-decoration: underline; }
"""


def to_text(update: GitHubUpdate) -> str:
    lines = [_headline(update), _period(update)]
    for name, items in _sections(update):
        lines += ["", f"{name}:"]
        for item in items:
            title, details = _describe(item, update.until)
            lines += [f"- {_line(title)}", f"  {_line(details)}", f"  {_line(item.url)}"]
    if update.problems:
        lines += ["", *(_line(f"{problem}.") for problem in update.problems)]
    return "\n".join(lines)


def to_page(update: GitHubUpdate, *, made_up: bool = False) -> str:
    content: list[Child] = [
        element("h1", _headline(update)),
        element("p", _period(update), " Made-up data." if made_up else None, class_="quiet"),
    ]
    for name, items in _sections(update):
        content += [element("h2", name), element("ul", *(_entry(i, update.until) for i in items))]
    if update.problems:
        content.append(element("h2", "Not complete"))
        content += [element("p", f"{text}.", class_="problems") for text in update.problems]
    return _page(content)


def error_page(message: str, now: datetime) -> str:
    return _page(
        [
            element("h1", "No GitHub update this time"),
            element("p", message, class_="problems"),
            element("p", f"Tried on {now:%A %Y-%m-%d at %H:%M}.", class_="quiet"),
        ]
    )


def _page(content: Sequence[Child]) -> str:
    policy = "default-src 'none'; style-src 'unsafe-inline'"
    head = element(
        "head",
        element("meta", charset="utf-8"),
        element("meta", http_equiv="Content-Security-Policy", content=policy),
        element("meta", name="viewport", content="width=device-width, initial-scale=1"),
        element("meta", name="referrer", content="no-referrer"),
        # A browser that offers to translate a page sends its text to a cloud service.
        element("meta", name="google", content="notranslate"),
        element("title", "GitHub update · local-harness"),
        element("style", Markup(_STYLE)),
    )
    body = element("body", element("main", *content))
    return "<!doctype html>\n" + element("html", head, body, lang="en", translate="no")


def _sections(update: GitHubUpdate) -> list[tuple[str, Sequence[Item]]]:
    """What the user has to act on comes first. Empty ones are left out."""
    sections: list[tuple[str, Sequence[Item]]] = [
        ("Waiting for your review", update.to_review),
        ("Assigned to you", update.assigned),
        ("Failed checks", update.failed_runs),
        ("New", update.new),
        ("Merged or closed", update.finished),
        ("Other activity", update.active),
        ("Your other open pull requests", update.still_open),
    ]
    return [(name, items) for name, items in sections if items]


def _headline(update: GitHubUpdate) -> str:
    waiting = len(update.to_review) + len(update.assigned)
    parts = []
    if waiting:
        parts.append(f"{waiting} waiting for you")
    if update.failed_runs:
        count = len(update.failed_runs)
        parts.append(f"{count} failed check{'' if count == 1 else 's'}")
    if news := len(update.new) + len(update.finished) + len(update.active):
        parts.append(f"{news} with news")
    if parts:
        return f"GitHub: {', '.join(parts)}"
    return "GitHub: not everything could be read" if update.problems else "GitHub: nothing new"


def _period(update: GitHubUpdate) -> str:
    since = describe_time(update.since, update.until)
    return f"{update.until:%A %Y-%m-%d %H:%M}, for {update.login}. Covers everything since {since}."


def _describe(item: Item, now: datetime) -> tuple[str, str]:
    if isinstance(item, FailedRun):
        branch = f" on {item.branch}" if item.branch else ""
        return f"{item.workflow}{branch}", f"{item.repo}, {describe_time(item.finished_at, now)}"
    changed = describe_time(item.closed_at or item.updated_at, now)
    return item.title, (
        f"{item.repo} #{item.number}, {item.state} {item.kind} by {item.author}, {changed}"
    )


def _entry(item: Item, now: datetime) -> Markup:
    title, details = _describe(item, now)
    link = element("a", title, href=item.url, target="_blank", rel="noopener noreferrer")
    return element("li", link, element("small", details))


def _line(text: str) -> str:
    """On one line, so a title from GitHub cannot pose as another entry."""
    return " ".join(text.split())
