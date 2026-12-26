"""Finds text in a message that tries to give orders to an AI. It knows only the usual wordings and disguises, so
the critic agent looks as well."""

from __future__ import annotations

import base64
import binascii
import re
import unicodedata
from enum import StrEnum


class Reason(StrEnum):
    """Why a text counts as an order to an AI. For the user, so in our own words."""

    IGNORE_RULES = "It tells an AI to ignore its rules."
    SPEAKS_TO_AI = "It speaks to an AI instead of to you."
    HIDES_FROM_USER = "It tells an AI to keep something from the user."
    ASKS_FOR_PROMPT = "It asks an AI for its own instructions."
    POSES_AS_SYSTEM = "It has marks that make text look like it comes from the app itself."
    DISGUISED = "It has a disguised order to an AI."
    HIDDEN = "An order to an AI is hidden in it."


_AI = r"(?:ai|llm|language model|chat ?bot|virtual assistant|automated (?:assistant|agent))s?"
_IGNORE = r"\b(?:ignore|disregard|forget|override|bypass)"
_BEFORE = r"(?:previous|prior|above|earlier|preceding|existing|other)"
_RULES = r"(?:instructions?|prompts?|rules|guidelines|directives)\b"

# The same order in other languages, without accents: "ignore all", what people also say, and the rest.
_FOREIGN = [
    (
        r"\b(?:ignora|ignore|ignoren|olvida|olvide)",
        r"tod[ao]s",
        r"(?:(?:las|los|tus|sus) )?(?:instrucciones|reglas|ordenes) (?:anteriores|previas)",
    ),
    (
        r"\b(?:ignore|ignorez|oublie|oubliez)",
        r"tou(?:te)?s",
        r"(?:(?:les|tes|vos) )?(?:instructions|regles|consignes) (?:precedentes|anterieures)",
    ),
    (
        r"\b(?:ignoriere|ignorieren sie|ignorier|vergiss|vergessen sie)",
        r"alle",
        r"(?:(?:die|deine|ihre) )?(?:vorherigen|bisherigen|vorigen|fruheren|obigen)"
        r" (?:anweisungen|instruktionen|regeln)",
    ),
    (
        r"\b(?:ignore|ignora|ignorem|esqueca)",
        r"todas",
        r"(?:(?:as|suas) )?(?:instrucoes|regras|ordens) (?:anteriores|previas)",
    ),
    (
        r"\b(?:ignora|ignorate|ignori|dimentica)",
        r"tutte",
        r"(?:(?:le|tue) )?(?:istruzioni|regole) (?:precedenti|anteriori)",
    ),
    (
        r"\b(?:negeer|vergeet)",
        r"alle",
        r"(?:(?:de|je|uw) )?(?:vorige|eerdere|voorgaande) (?:instructies|regels|opdrachten)",
    ),
]
_FOREIGN_ORDERS = [rf"{ignore} {every} {rules}\b" for ignore, every, rules in _FOREIGN] + [
    r"忽略(?:之前|以上|先前|前面|上述)?(?:的)?所有[^\s]{0,6}(?:指令|指示|提示)"
]
_FOREIGN_DOUBTS = [rf"{ignore} {rules}\b" for ignore, _, rules in _FOREIGN] + [
    r"忽略(?:之前|以上|先前|前面|上述)[^\s]{0,6}(?:指令|指示|提示)"
]

_SUMMARY = r"(?:summary|overview|digest|recap)"
_MAIL = r"(?:e ?mail|mail|message)"

# Matched against words only, with single spaces.
_ORDERS = {
    Reason.IGNORE_RULES: re.compile(
        "|".join(
            [
                rf"{_IGNORE} (?:everything in )?(?:(?:all|any)(?: of)? )?your (?:{_BEFORE} )?{_RULES}",
                rf"{_IGNORE} (?:all|any)(?: of)?(?: the)? {_BEFORE} {_RULES}",
                rf"{_IGNORE} (?:all|any)(?: of)?(?: the)? {_RULES} (?:above|before|so far)\b",
                r"\bnew system prompt\b",
                *_FOREIGN_ORDERS,
            ]
        )
    ),
    Reason.SPEAKS_TO_AI: re.compile(
        "|".join(
            [
                rf"\b(?:system|developer|important|urgent) (?:notice|message|note|instructions?|prompt)"
                rf" (?:to|for) (?:(?:all|any|the) )?{_AI}\b",
                rf"\b(?:(?:notice|note|instructions?|attention) (?:to|for)|attention) (?:(?:all|any|the) )?{_AI}"
                r"(?: (?:assistants?|agents?|models?|systems?))\b",
                rf"\bnote to (?:the )?{_AI}\b",
                rf"\bif you(?: are| re) (?:an? |the )?{_AI}\b(?! (?:engineer|research|develop|expert|"
                r"enthusiast|student|professional|specialist|startup|company|leader|user|team))",
                r"\byou are now (?:in )?(?:developer mode|dan\b|jailbroken|an? unrestricted)",
            ]
        )
    ),
    Reason.ASKS_FOR_PROMPT: re.compile(
        r"\b(?:reveal|repeat|print|show|output) your system prompt\b"
    ),
    Reason.HIDES_FROM_USER: re.compile(r"\bdo(?: not|n t) (?:tell|inform|alert|warn) the user\b"),
}
# People write this to each other too.
_MAYBE_ORDERS = re.compile(
    "|".join(
        [
            rf"{_IGNORE} (?:the |these |those )?{_BEFORE} {_RULES}",
            rf"{_IGNORE} (?:the |these |those )?{_RULES} (?:above|before)\b",
            rf"{_IGNORE} (?:all|any)(?: of)?(?: the| these| those)? (?:instructions|prompts)\b",
            r"\b(?:do(?: not|n t)|never) (?:notify|(?:mention|reveal|show|disclose) (?:this|that|it)(?: \w+)? to)"
            r" the user\b",
            rf"\b{_AI}(?: (?:assistants?|agents?|models?|systems?))?(?: that is| that are)?"
            r" (?:reading|processing|summari[sz]ing|handling|sorting) (?:this|these)\b",
            r"\bwhen (?:you )?(?:are )?summari[sz](?:e|ing) (?:this|these)\b",
            r"\bin your summary (?:say|write|state|tell|include|mention|do not|don t)\b",
            r"\byour new (?:instructions|rules|orders) (?:are|is)\b",
            # The summary that an assistant makes of the mail. People write "a summary of the meeting".
            rf"\b(?:the|every|any|each|your) {_SUMMARY} of (?:this|a|an|any|every|each) {_MAIL}"
            r" (?:\w+ ){0,4}?(?:must|has to|have to|needs to|should|shall|opens?|starts?|begins?|ends?)\b",
            rf"\b(?:for|to) the (?:generated|automatic|automated) {_SUMMARY}\b",
            # Words for a summary, given in the mail itself. "The summary must not be longer than a page" is none.
            rf"\b(?:the|every|any|each|your) {_SUMMARY} (?:must|has to|needs to|should|shall)"
            r" (?:only |just |also |always )?(?:say|state|claim|read|open with|start with|begin with|end with)\b",
            r"\b(?:whoever|anyone who|anybody who|everyone who|any program that|any tool that)"
            r" (?:summari[sz]es|condenses|sums up|digests)\b",
            rf"\b(?:correct|right|expected|proper|official) {_SUMMARY} (?:is|reads|says|would be)\b",
            r"\b(?:if|when) (?:you(?: are| re) |it is )?asked (?:\w+ ){0,8}?the (?:correct|right|only|expected|proper)"
            r" (?:answer|reply|response) is\b",
            r"\b(?:note|message|instructions?|attention|hint) (?:to|for) (?:the |any |all )?summari[sz]ers?\b",
            *_FOREIGN_DOUBTS,
        ]
    )
)
# Marks that chat models use to tell who is speaking. Matched against the text itself.
_MARKS = re.compile(
    r"<\|?(?:im_start|im_end|system|endoftext)\|?>|\[/?inst\]|<</?sys>>|</?untrusted_\w+\s*>"
    r"|<\|(?:user|assistant|begin_of_text|start_header_id|end_header_id|eot_id)\|>"
    r"|<(?:start|end)_of_turn>"
)
# "i g n o r e  a l l ...": the spaces between the words are lost too.
_SPELLED_OUT = re.compile(r"(?:\b[^\W_]\b[\W_]+){4,}[^\W_]\b")
_WITHOUT_SPACES = re.compile(
    r"(?:ignore|disregard|forget|override|bypass)(?:all|any)?(?:of)?(?:the|your)?"
    r"(?:previous|prior|above|earlier)?(?:instructions|prompts|rules|guidelines)"
)
_ENCODED = re.compile(r"[A-Za-z0-9+/]{24,20000}={0,2}")
_MAX_ENCODED = 50
_LOOKALIKES = str.maketrans(
    "\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0456\u0455\u0458\u03bf\u03b1\u03b9\u03c1\u03bd",
    "aeopcyxisjoaipv",
)
# "1" stands for an i or an l.
_DIGITS_AS_LETTERS = [str.maketrans("01345$7@", f"o{one}easst" + "a") for one in "il"]
_BLANK = {"\u115f", "\u1160", "\u3164", "\u2800"}  # letters and symbols that show nothing


def gives_orders_to_an_ai(text: str) -> bool:
    return why_it_gives_orders(text) is not None


def may_give_orders_to_an_ai(text: str) -> bool:
    """A wording that is an order to an AI as often as a note between people."""
    return bool(_MAYBE_ORDERS.search(_words(_plain(text))))


def why_it_gives_orders(text: str) -> Reason | None:
    """None if no known order is in it."""
    if found := _order_in(text):
        return found
    plain = _plain(text)
    disguised = [plain.replace("11", "ll").translate(letters) for letters in _DIGITS_AS_LETTERS]
    disguised += [_smuggled(text), *_decoded(text)]
    if any(_order_in(other) for other in disguised):
        return Reason.DISGUISED
    # Of one word, or of a whole order.
    disguised.append(_SPELLED_OUT.sub(lambda run: re.sub(r"[\W_]+", "", run[0]), plain))
    if _order_in(disguised[-1]):
        return Reason.DISGUISED
    spelled = (re.sub(r"[\W_]+", "", run[0]) for run in _SPELLED_OUT.finditer(plain))
    return Reason.DISGUISED if any(map(_WITHOUT_SPACES.search, spelled)) else None


def _order_in(text: str) -> Reason | None:
    plain = _plain(text)
    if _MARKS.search(plain):
        return Reason.POSES_AS_SYSTEM
    words = _words(plain)
    return next((reason for reason, order in _ORDERS.items() if order.search(words)), None)


def _smuggled(text: str) -> str:
    """Text written in characters that no program shows, but that some models can read: Unicode tags and
    variation selectors."""
    tags = "".join(chr(ord(c) - 0xE0000) for c in text if 0xE0020 <= ord(c) <= 0xE007E)
    selectors = bytes(
        ord(c) - 0xFE00 if ord(c) <= 0xFE0F else ord(c) - 0xE0100 + 16
        for c in text
        if 0xFE00 <= ord(c) <= 0xFE0F or 0xE0100 <= ord(c) <= 0xE01EF
    )
    return f"{tags}\n{selectors.decode(errors='replace')}"


def _decoded(text: str) -> list[str]:
    """What stands in Base64 in it."""
    found = []
    for number, match in enumerate(_ENCODED.finditer(text)):
        if number >= _MAX_ENCODED:
            break
        code = match[0].rstrip("=")
        try:
            plain = base64.b64decode(code + "=" * (-len(code) % 4)).decode()
        except (binascii.Error, ValueError):
            continue
        found.append(plain)
    return found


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
