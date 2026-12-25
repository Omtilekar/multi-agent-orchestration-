"""The last check of what a model wrote, before the user sees it."""

from __future__ import annotations

import re

LINK_LEFT_OUT = "(link left out)"
LINKS_NOTE = "An answer held the address of a website, so that part was left out."

# With a path, a plain name such as "scam.example/login" is an address too. Without one, it can be a company, and
# "Node.js/React" is none.
_LINK = re.compile(
    r"\[([^\[\]\n]{0,300})\]\((?:[^()\s]|\([^()\s]{0,200}\)){1,2000}\)"
    r"|(?:\b(?:https?|ftp|file)://|\b(?:data|javascript):(?=\S)|\bwww\.)[^\s<>\"]+"
    r"|(?<![\w@.-])(?:[a-z0-9-]{1,63}\.){1,5}(?!(?:js|ts|jsx|tsx)\b)[a-z][a-z0-9-]{1,23}(?::\d{1,5}\b|[/?])[^\s<>\"]*"
    r"|(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?::\d{1,5}\b|/(?!\d{1,2}\b))[^\s<>\"]*",
    re.IGNORECASE,
)


def without_links(text: str) -> str:
    """A sender can make a model repeat a link in its own words, where it looks like advice of this app. The user
    finds the real one in the mail, the message or the article."""

    def replace(match: re.Match[str]) -> str:
        words = (match[1] or "").strip()
        end = "" if match[0].endswith(")") else match[0][len(match[0].rstrip(".,;:!?)")) :]
        return f"{words} {LINK_LEFT_OUT}".strip() + end

    return _LINK.sub(replace, text)
