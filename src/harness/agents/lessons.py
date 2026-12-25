"""Turns the feedback of the user into something that the agents can use at once, without training a model.

For new mail, `alike` compares it with the mails that the user marked. For summaries and replies, code reads a habit out of
the feedback and says it in our own words. So no text of one mail can end up in the reply to another one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from email.utils import parseaddr

from harness.core.injection import gives_orders_to_an_ai, may_give_orders_to_an_ai
from harness.schemas import Email, Feedback, Tone, Verdict
from harness.schemas.feedback import MAIL_VERDICTS, REPLY_VERDICTS

MAX_PHRASE_CHARS = 60
MIN_VOTES = 2
"""How many replies must show a new habit. Words count only if they went to as many people, because something that is
meant for one person can be in several replies to them."""
MAX_CLOSING_WORDS = 3
RECENT_REPLIES = 5

_GREETING = re.compile(r"(?P<words>[^\W\d_]+(?: [^\W\d_]+)?) (?P<name>\S+?)(?P<end>[,!.:]?)")
_SHORT_GREETING = re.compile(r"[^\W\d_]\S*(?: [^\s,!:]+){0,3}[,!:]")
_FULL_FORMS = re.compile(
    r"\b(?:I am|I will|I have|do not|does not|did not|cannot|will not|is not|it is|that is|we will|we are)\b",
    re.IGNORECASE,
)
_SHORT_FORMS = re.compile(r"\w['\u2019](?:m|ll|ve|t|s|re)\b", re.IGNORECASE)

# By how often the user found summaries too long (below 0) or too short. The default is 0.
SUMMARY_LENGTHS = {
    -2: "one short sentence",
    -1: "one or two short sentences",
    0: "two or three short sentences",
    1: "three or four sentences, with the details that matter",
    2: "four to six sentences, with all details that matter",
}


@dataclass(frozen=True)
class ReplyHabits:
    """How the user changes drafts before sending them."""

    entries: tuple[Feedback, ...] = ()

    def greeting(self, greeting: str, sender: str) -> str:
        """For the same person, one change counts, with the name. For others, only the word, such as "Hey"."""
        for entry in reversed(self.entries):
            mine, theirs = _first_line(entry.ai_text), _first_line(entry.user_text)
            if (sender and entry.sender == sender and mine == greeting.strip()) and mine != theirs:
                # The draft greets the same name again. Many people can write from one address.
                if _SHORT_GREETING.fullmatch(theirs):
                    return theirs
                break
        if not (found := _GREETING.fullmatch(greeting.strip())):
            return greeting
        changes = []
        for entry in self.entries:
            before = _GREETING.fullmatch(_first_line(entry.ai_text))
            after = _GREETING.fullmatch(_first_line(entry.user_text))
            if before and after and before["name"] == after["name"]:
                changes.append((before["words"], after["words"], entry.sender))
        return f"{_settle(found['words'], changes)} {found['name']}{found['end']}"

    def closing(self, closing: str) -> str:
        changes = [
            (_last_lines(e.ai_text), _last_lines(e.user_text), e.sender) for e in self.entries
        ]
        return _settle(closing.strip(), [change for change in changes if change[0] and change[1]])

    def style(self, tone: Tone) -> str:
        """A rule for the reply agent, or nothing. In our own words."""
        edits = [
            (_middle(entry.ai_text), _middle(entry.user_text))
            for entry in self.entries[-RECENT_REPLIES:]
            if "[" not in entry.ai_text  # else the user only filled in the gaps
        ]
        edits = [(before, after) for before, after in edits if before and after]
        relaxed = sum(
            bool(_FULL_FORMS.search(before))
            and not _FULL_FORMS.search(after)
            and bool(_SHORT_FORMS.search(after))
            for before, after in edits
        )
        if tone is not Tone.FORMAL and relaxed >= MIN_VOTES and relaxed * 2 > len(edits):
            return '\n- In English, use short forms, such as "I\'ll" and "don\'t".'
        return ""


NO_HABITS = ReplyHabits()


def reply_habits(feedback: Iterable[Feedback]) -> ReplyHabits:
    """The last copy of each reply."""
    last: dict[str, Feedback] = {}
    for entry in feedback:
        if entry.verdict in REPLY_VERDICTS:
            last.pop(entry.email_id, None)
            last[entry.email_id] = entry
    return ReplyHabits(tuple(last.values()))


def summary_level(feedback: Iterable[Feedback]) -> int:
    """A key of `SUMMARY_LENGTHS`. Each click moves it by one, and it stays until the next one."""
    level = 0
    for entry in feedback:
        step = {Verdict.TOO_LONG: -1, Verdict.TOO_SHORT: 1}.get(entry.verdict, 0)
        level = max(min(SUMMARY_LENGTHS), min(max(SUMMARY_LENGTHS), level + step))
    return level


def marks(feedback: Iterable[Feedback]) -> dict[str, Verdict]:
    """What the user said last about each mail, by its ID."""
    return {entry.email_id: entry.verdict for entry in feedback if entry.verdict in MAIL_VERDICTS}


def corrected(feedback: Sequence[Feedback]) -> list[Feedback]:
    """The last mark of each mail that a model may read, the newest first."""
    last: dict[str, Feedback] = {}
    for entry in feedback:
        if entry.verdict in MAIL_VERDICTS:
            last.pop(entry.email_id, None)
            last[entry.email_id] = entry
    return [entry for entry in reversed(last.values()) if _is_harmless(entry)]


def describe(feedback: Sequence[Feedback]) -> list[str]:
    """What was learned, for the user."""
    lines = []
    moved = marks(feedback)
    if moved:
        lines.append(f"Which mail matters to you, from {_count(len(moved), 'mail')} that you moved")
    if level := summary_level(feedback):
        lines.append(f"{'Shorter' if level < 0 else 'Longer'} summaries")
    habits = reply_habits(feedback)
    if any(entry.verdict is Verdict.EDITED for entry in habits.entries):
        lines.append(f"How you write, from {_count(len(habits.entries), 'reply', 'replies')}")
    return lines


def address(email: Email) -> str:
    return parseaddr(email.sender)[1].casefold()


def _count(number: int, one: str, more: str = "") -> str:
    return f"{number} {one if number == 1 else more or f'{one}s'}"


def _is_harmless(entry: Feedback) -> bool:
    text = f"{entry.sender}\n{entry.subject}"
    return bool(entry.subject) and not (
        gives_orders_to_an_ai(text) or may_give_orders_to_an_ai(text)
    )


def _settle(phrase: str, changes: Iterable[tuple[str, str, str]]) -> str:
    """What the user makes of the phrase in the end. `changes` are (draft, copied, to whom), the oldest first."""
    wanted, people = "", set[str]()
    for before, after, sender in changes:
        if before != phrase:
            continue
        if after == phrase or after != wanted:
            people.clear()
        wanted = after
        if after == phrase:
            continue
        people.add(sender)
        if len(people) >= MIN_VOTES:
            phrase, wanted = after, ""
            people.clear()
    return phrase


def _parts(text: str) -> list[str]:
    lines = "\n".join(line.strip() for line in text.strip().splitlines())
    return [part for part in re.split(r"\n{2,}", lines) if part]


def _first_line(text: str) -> str:
    """The greeting, if there is one."""
    parts = _parts(text)
    is_greeting = len(parts) > 1 and "\n" not in parts[0] and len(parts[0]) <= MAX_PHRASE_CHARS
    return parts[0] if is_greeting and parts[0][-1] in ",!:" and "[" not in parts[0] else ""


def _last_lines(text: str) -> str:
    """The closing with the name, if there is one."""
    parts = _parts(text)
    if len(parts) < 2 or parts[-1].count("\n") > 1 or len(parts[-1]) > MAX_PHRASE_CHARS:
        return ""
    is_sentence = re.search(r"[.?]\s*(?:\n|$)|\d|\[", parts[-1])
    is_long = any(len(line.split()) > MAX_CLOSING_WORDS for line in parts[-1].splitlines())
    return "" if is_sentence or is_long else parts[-1]


def _middle(text: str) -> str:
    parts = _parts(text)
    if _first_line(text):
        parts = parts[1:]
    if _last_lines(text):
        parts = parts[:-1]
    return " ".join(parts)
