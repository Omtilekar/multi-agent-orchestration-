"""Builds HTML. All text on the pages goes through `element`, which escapes it."""

from __future__ import annotations

import html


class Markup(str):
    """HTML that `element` made. Never make one from stored text."""

    __slots__ = ()


type Child = Markup | str | None


def element(name: str, /, *children: Child, **attributes: str | float | None) -> Markup:
    """`class_="x"` becomes `class="x"` and `aria_label` becomes `aria-label`. None is left out.
    Also makes SVG."""
    shown = "".join(
        f' {key.rstrip("_").replace("_", "-")}="{_escape(str(value))}"'
        for key, value in attributes.items()
        if value is not None
    )
    start = f"<{name}{shown}>"
    if name in {"input", "link", "meta"}:
        return Markup(start)
    return Markup(f"{start}{join(*children)}</{name}>")


def join(*children: Child) -> Markup:
    return Markup(
        "".join(
            child if isinstance(child, Markup) else _escape(child)
            for child in children
            if child is not None
        )
    )


def multiline(text: str) -> Markup:
    """Keeps the line breaks, for a text field."""
    return Markup("\n".join(_escape(line) for line in text.split("\n")))


def _escape(text: str) -> str:
    """Also without control characters: some turn the direction of the text around, so that it reads as
    something else."""
    return html.escape("".join(char if char.isprintable() else " " for char in text))
