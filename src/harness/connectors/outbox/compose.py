"""Puts a reply together. No model takes part: it decides neither who gets the reply nor what is in it."""

from __future__ import annotations

from harness.connectors.gmail.tools import visible
from harness.schemas import Email, NewReply


def answer(email: Email, text: str) -> NewReply | None:
    """None if there is nobody to send it to, or nothing to send. Only the sender gets it, no one in copy."""
    text = "".join(map(_plain, text.replace("\r\n", "\n"))).strip()
    if not email.answer_to or not text:
        return None
    subject = " ".join(
        "".join(c if c.isprintable() else " " for c in visible(email.subject)).split()
    )
    if not subject.casefold().startswith("re:"):
        subject = f"Re: {subject}".strip()
    return NewReply(
        email_id=email.id,
        to=email.answer_to,
        subject=subject,
        text=text,
        thread_id=email.thread_id,
        message_ids=email.message_ids,
    )


def _plain(character: str) -> str:
    """Nothing that the user could not see on the page. The two joiners are invisible too, but some scripts and emojis
    fall apart without them."""
    if character.isprintable() or character in "\n\t\u200c\u200d":
        return character
    return " " if character.isspace() else ""
