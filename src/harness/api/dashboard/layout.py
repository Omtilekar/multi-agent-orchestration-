"""The frame around every page, and the small parts that several pages use."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from harness.api.dashboard.html import Child, Markup, element, join
from harness.api.dashboard.project import AGENT_NAMES, GITHUB_URL


class View(StrEnum):
    """The lists. The value is also the address."""

    RUNS = "runs"
    TASKS = "tasks"
    CALLS = "calls"
    FLAGS = "flags"


TITLES = {
    View.RUNS: "Runs",
    View.TASKS: "Tasks",
    View.CALLS: "Audit log",
    View.FLAGS: "Critic flags",
}
# The mark is there for people who do not see the colors apart.
_LOOKS = {
    "ok": ("good", "✓"),
    "done": ("good", "✓"),
    "running": ("busy", "▶"),
    "queued": ("quiet", "○"),
    "partial": ("warning", "~"),
    "unfinished": ("warning", "?"),
    "failed": ("critical", "✕"),
    "error": ("critical", "✕"),
    "cancelled": ("quiet", "-"),
    "abandoned": ("quiet", "-"),
    "withheld": ("critical", "!"),
    "doubtful": ("warning", "!"),
    "blocked": ("critical", "✕"),
    "mistake": ("quiet", "↺"),
    "warning": ("warning", "!"),
}


@dataclass(frozen=True)
class Shell:
    demo: bool = False
    """The records are made up. The pages say so, and offer to play a sample run."""
    base: str = ""
    """Where the pages are, if they are a part of another app. Such as `/agents`."""

    def url(self, path: str) -> str:
        """The address of a page of the dashboard. `path` starts with a slash."""
        return self.base + path

    def page(
        self, title: str, current: str | None, *content: Child, reload_after: int | None = None
    ) -> str:
        """`title` is saved in the browser history, so never put stored text in it. `current` is the
        address of the page in the menu. `reload_after` is in seconds."""
        pages = {"/": "Overview", **{f"/{view}": name for view, name in TITLES.items()}}
        links = [
            element("a", name, href=self.url(url), aria_current="page" if url == current else None)
            for url, name in pages.items()
        ]
        data = "Made-up data" if self.demo else "Your data"
        head = element(
            "head",
            element("meta", charset="utf-8"),
            element("meta", name="viewport", content="width=device-width, initial-scale=1"),
            # A browser that offers to translate a page sends its text to a cloud service.
            element("meta", name="google", content="notranslate"),
            element("meta", http_equiv="refresh", content=reload_after) if reload_after else None,
            element("title", f"{title} · local-harness"),
            element("link", rel="stylesheet", href=self.url("/style.css")),
        )
        body = element(
            "body",
            element(
                "header",
                element("a", "local-harness", href=self.url("/"), class_="brand"),
                element("nav", *links, aria_label="Pages of the dashboard"),
                element("span", data, class_="data made-up" if self.demo else "data"),
                github_link("GitHub"),
            ),
            element("main", *content),
            class_="live" if reload_after else None,
        )
        return "<!doctype html>\n" + element("html", head, body, lang="en", translate="no")

    def message(self, title: str, text: str) -> str:
        return self.page(
            title, None, element("section", element("h1", title), element("p", text), class_="band")
        )

    def play_button(self) -> Markup | None:
        if not self.demo:
            return None
        button = element("button", "Play a sample run", type="submit", class_="primary")
        return element("form", button, method="post", action=self.url("/play"), class_="play")


def github_link(text: str, class_: str = "github") -> Markup:
    """The only link that leaves this PC. The site is not told where the visitor came from."""
    return element(
        "a",
        text,
        element("span", " ↗", aria_hidden="true"),
        href=GITHUB_URL,
        target="_blank",
        rel="noopener noreferrer",
        class_=class_,
    )


def agent_name(agent: str) -> str:
    return AGENT_NAMES.get(agent, agent)


def status_with_error(status: str, error_type: str | None) -> Markup:
    return join(badge(status), element("small", error_type) if error_type else None)


def badge(status: str) -> Markup:
    look, mark = _LOOKS.get(status, ("quiet", "?"))
    return element(
        "span", element("span", mark, aria_hidden="true"), status, class_=f"badge {look}"
    )


def moment(at: datetime, *, only_time: bool = False) -> Markup:
    local = at.astimezone()
    text = f"{local:%H:%M}" if only_time else f"{local:%Y-%m-%d %H:%M:%S}"
    return element("time", text, datetime=at.isoformat())


def took(seconds: float) -> str:
    if seconds < 1:
        return f"{seconds * 1000:.0f} ms"
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, rest = divmod(round(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes} min" if hours else f"{minutes} min {rest} s"


def count(number: int, thing: str) -> str:
    return f"{number:,} {thing}{'' if number == 1 else 's'}"
