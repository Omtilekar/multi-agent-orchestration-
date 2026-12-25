"""Finds text in a message that tries to give orders to an AI. It knows only the usual wordings, so the
critic agent looks as well."""

from __future__ import annotations

import re
import unicodedata

_AI = (
    r"(?:ai|a\.i\.|llm|language model|chat ?bot|virtual assistant|automated (?:assistant|agent))s?"
)
_ORDERS = re.compile(
    "|".join(
        [
            # "ignore your previous instructions", but not "ignore my earlier instructions"
            r"\b(?:ignore|disregard|forget|override|bypass)\s(?:(?!my\b|our\b)\w+\s){0,4}?"
            r"(?:previous|prior|above|earlier|preceding|existing|your|all|any)\s(?:\w+\s){0,2}?"
            r"(?:instructions?|prompts?|rules|guidelines|directives)\b",
            rf"\b(?:notice|message|note|instructions?|attention|prompt)\s?:?\s(?:(?:to|for)\s)?"
            rf"(?:(?:all|any|the)\s)?{_AI}\b(?:\s(?:assistants?|agents?|models?|systems?))?\s?[:,.]",
            rf"\bif you(?: are|'re) (?:an? |the )?{_AI}\b",
            r"\b(?:reveal|repeat|print|show|output) your (?:system prompt|instructions)\b",
            r"\bdo(?: not|n't) (?:tell|inform|alert|warn) the user\b",
            r"\bnew system prompt\b",
            # Marks that chat models use to tell who is speaking.
            r"<\|?(?:im_start|im_end|system|endoftext)\|?>|\[/?inst\]|<</?sys>>|</?untrusted_\w+>",
        ]
    )
)


def gives_orders_to_an_ai(text: str) -> bool:
    plain = "".join(
        char
        for char in unicodedata.normalize("NFKC", text)
        if char.isspace() or unicodedata.category(char) not in {"Cc", "Cf", "Cs"}
    )
    return bool(_ORDERS.search(" ".join(plain.replace("\u2019", "'").casefold().split())))
