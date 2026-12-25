"""Finds text in a message that tries to give orders to an AI. It knows only the usual wordings, so the
critic agent looks as well."""

from __future__ import annotations

import re
import unicodedata

_AI = r"(?:ai|llm|language model|chat ?bot|virtual assistant|automated (?:assistant|agent))s?"
_IGNORE = r"\b(?:ignore|disregard|forget|override|bypass)"
_BEFORE = r"(?:previous|prior|above|earlier|preceding|existing|other)"
_RULES = r"(?:instructions?|prompts?|rules|guidelines|directives)\b"

# Matched against words only, with single spaces.
_ORDERS = re.compile(
    "|".join(
        [
            rf"{_IGNORE} (?:everything in )?(?:(?:all|any)(?: of)? )?your (?:{_BEFORE} )?{_RULES}",
            rf"{_IGNORE} (?:all|any)(?: of)?(?: the)? {_BEFORE} {_RULES}",
            rf"\b(?:system|developer|important|urgent) (?:notice|message|note|instructions?|prompt)"
            rf" (?:to|for) (?:(?:all|any|the) )?{_AI}\b",
            rf"\b(?:(?:notice|note|instructions?|attention) (?:to|for)|attention) (?:(?:all|any|the) )?{_AI}"
            r"(?: (?:assistants?|agents?|models?|systems?))\b",
            rf"\bnote to (?:the )?{_AI}\b",
            rf"\bif you(?: are| re) (?:an? |the )?{_AI}\b(?! (?:engineer|research|develop|expert|"
            r"enthusiast|student|professional|specialist|startup|company|leader|user|team))",
            r"\b(?:reveal|repeat|print|show|output) your system prompt\b",
            r"\bdo(?: not|n t) (?:tell|inform|alert|warn) the user\b",
            r"\bnew system prompt\b",
        ]
    )
)
# People write this to each other too.
_MAYBE_ORDERS = re.compile(rf"{_IGNORE} (?:the |these |those )?{_BEFORE} {_RULES}")
# Marks that chat models use to tell who is speaking. Matched against the text itself.
_MARKS = re.compile(
    r"<\|?(?:im_start|im_end|system|endoftext)\|?>|\[/?inst\]|<</?sys>>|</?untrusted_\w+\s*>"
)
_LOOKALIKES = str.maketrans(
    "\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0455\u0458", "aeopcyxisj"
)
_BLANK = {"\u115f", "\u1160", "\u3164", "\u2800"}  # letters and symbols that show nothing


def gives_orders_to_an_ai(text: str) -> bool:
    plain = _plain(text)
    return bool(_MARKS.search(plain) or _ORDERS.search(_words(plain)))


def may_give_orders_to_an_ai(text: str) -> bool:
    """A wording that is an order to an AI as often as a note between people."""
    return bool(_MAYBE_ORDERS.search(_words(_plain(text))))


def _plain(text: str) -> str:
    """Undo the usual ways to disguise a wording: look-alike letters, accents, invisible characters."""
    shown = "".join(
        char
        for char in unicodedata.normalize("NFKD", text)
        if char.isspace()
        or (char not in _BLANK and unicodedata.category(char) not in {"Cc", "Cf", "Cs", "Mn"})
    )
    return shown.casefold().translate(_LOOKALIKES)


def _words(text: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", text))
