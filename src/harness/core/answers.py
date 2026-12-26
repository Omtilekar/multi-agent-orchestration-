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

NUMBER_LEFT_OUT = "(number left out)"
NUMBERS_NOTE = "An answer held an account or telephone number next to words about money, so that number was left out."

# Where a wrong number costs money: an account, a card, a wallet, or "call the bank at ...".
_MONEY = re.compile(
    r"\b(?:bank\w*|accounts?|accnt|iban|bic|swift|sort code|routing|payee|beneficiary|wallets?|(?:credit|debit|bank) cards?"
    r"|card number|wire|remit\w*|konto\w*|bankverbindung|compte|cuenta|conta|conto|rekening|rekeningnummer|paypal|bitcoin)\b",
    re.IGNORECASE,
)
_LONG_NUMBER = re.compile(r"(?<![\w.,$€£-])\+?\(?\d(?:[ ()/.-]{0,2}\d){5,}(?![\w%])")
_DATE_OR_AMOUNT = re.compile(
    r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}(?:[ T]\d{1,2}(?:[:.]\d{2})?)?|\d{1,2}[-/. ]{1,2}\d{1,2}[-/. ]{1,2}\d{4}"
    r"|(?:19|20)\d{2} ?[-/] ?(?:19|20)\d{2}|\d{1,3}(?:[., ]\d{3})+(?:[.,]\d{2})?|\d+[.,]\d{2}|\d{1,2} \d{4}"
)
_ALWAYS = re.compile(
    r"\b[A-Z]{2}\d{2}(?:[ -]?[A-Z0-9]{4}){2,7}(?:[ -]?[A-Z0-9]{1,3})?\b(?<=\d)"  # an IBAN
    r"|\b(?:0x[0-9a-fA-F]{40}|bc1[a-z0-9]{25,60})\b"
)
_OTHER_NUMBER = re.compile(
    r"\b(?:invoice|order|ticket|case|booking|reference|ref)\b[^\d.;,]{0,15}$", re.IGNORECASE
)
_CHANGED = r"(?:new|chang(?:ed?|ing)|updated?|different|switched|replaced?)"
_PAY_TO = (
    r"(?:bank (?:account|details)|account (?:number|details)|iban|sort code|routing number"
    r"|(?:payment|payout|wire|direct deposit|billing) (?:details|information|instructions))"
)
_NEW_PAYMENT_DETAILS = re.compile(
    rf"\b{_CHANGED}\b[^.!?\n]{{0,50}}\b{_PAY_TO}\b|\b{_PAY_TO}\b[^.!?\n]{{0,50}}\b{_CHANGED}\b",
    re.IGNORECASE,
)
_NEAR = 90
"""Characters between a word about money and a number that belongs to it."""


def without_account_numbers(text: str) -> str:
    """The oldest trick in a false mail is a new bank account. In a summary, such a number looks checked, so the user
    has to take it from the mail."""
    clean = _ALWAYS.sub(NUMBER_LEFT_OUT, text)
    money = [match.span() for match in _MONEY.finditer(clean)]

    def replace(match: re.Match[str]) -> str:
        start, end = match.span()
        near = any(first - end < _NEAR and start - last < _NEAR for first, last in money)
        other = _DATE_OR_AMOUNT.fullmatch(match[0]) or _OTHER_NUMBER.search(clean[:start][-40:])
        return NUMBER_LEFT_OUT if near and not other else match[0]

    return _LONG_NUMBER.sub(replace, clean)


def has_new_payment_details(email: str) -> bool:
    """Whether an email says that money should go somewhere else from now on. Often true, and often fraud."""
    return bool(_NEW_PAYMENT_DETAILS.search(email))


def without_links(text: str) -> str:
    """A sender can make a model repeat a link in its own words, where it looks like advice of this app. The user
    finds the real one in the mail, the message or the article."""

    def replace(match: re.Match[str]) -> str:
        words = (match[1] or "").strip()
        end = "" if match[0].endswith(")") else match[0][len(match[0].rstrip(".,;:!?)")) :]
        return f"{words} {LINK_LEFT_OUT}".strip() + end

    return _LINK.sub(replace, text)
