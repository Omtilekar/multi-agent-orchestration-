"""Decides when a pop-up tells the user about important mail and Slack messages."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from threading import Lock
from typing import Any

from harness.api.home.desk import Desk, Slot
from harness.api.home.pages import conversation_name, important_ids, newest_for_user, sender
from harness.notifications import NotificationError
from harness.schemas import Card, HomeSettings

logger = logging.getLogger(__name__)

MAX_NAMES = 3
MAX_NAME_CHARS = 40

type Show = Callable[[str, str, str], None]
type _Found = tuple[Slot[Any], dict[str, str]]


@dataclass
class _Known:
    """What the user has been told, or saw when the page was opened."""

    slot: Slot[Any]
    """Another one, such as after another account was connected, starts again."""
    people: tuple[str, ...]
    ids: set[str]


class Notices:
    def __init__(self, desk: Desk, show: Show) -> None:
        self._desk = desk
        self._show = show
        self._lock = Lock()
        self._known: dict[Card, _Known] = {}
        self.url = ""
        """Opens on a click. Without the key, because Windows keeps it."""

    def check(self, now: datetime | None = None) -> None:
        """Called whenever something may have changed, and every few seconds for the end of the quiet hours."""
        settings = self._desk.settings
        now = now or datetime.now().astimezone()
        for card, find in ((Card.MAILS, self._mails), (Card.SLACK, self._messages)):
            people = settings.important_people
            found = find(people)
            if found is None:
                continue
            slot, names = found
            with self._lock:
                known = self._known.get(card)
                if known is None or known.slot is not slot:
                    self._known[card] = _Known(slot, people, set(names))
                    continue
                if known.people != people:  # old mail of a person who was just named is no news
                    before = find(known.people)
                    known.ids |= names.keys() - (before[1].keys() if before else set())
                    known.people = people
                new = {key: name for key, name in names.items() if key not in known.ids}
                wanted = settings.notify_mail if card is Card.MAILS else settings.notify_slack
                if not new or (wanted and is_quiet(settings, now)):
                    continue  # after the quiet hours they are still new
                known.ids.update(new)  # even if the pop-up fails: else it would be tried for ever
            if wanted:
                self._tell(card, list(dict.fromkeys(new.values())), len(new))

    def _mails(self, people: Sequence[str]) -> _Found | None:
        desk = self._desk
        if not desk.mails.value or not desk.is_sorted:  # the critic may still find it suspicious
            return None
        said = desk.marks  # what the user has marked is no news to them
        ids = important_ids(desk, people) - said.keys()
        return desk.mails, {
            email.id: sender(email) for email in desk.mails.value.emails if email.id in ids
        }

    def _messages(self, people: Sequence[str]) -> _Found | None:
        slot = self._desk.slack
        if not slot.value:
            return None
        found = ((c, newest_for_user(c, people)) for c in slot.value.conversations)
        return slot, {
            f"{c.id} {message.sent_at.isoformat()}": conversation_name(c)
            for c, message in found
            if message
        }

    def _tell(self, card: Card, names: list[str], count: int) -> None:
        """Only who it is from: Windows keeps the text for a while, and can show it on the lock screen."""
        what = "important mail" if card is Card.MAILS else "Slack conversation"
        title = f"New {what}" if count == 1 else f"{count} new {what}s"
        shown = [" ".join(name.split())[:MAX_NAME_CHARS] for name in names[:MAX_NAMES]]
        more = f" and {len(names) - MAX_NAMES} more" if len(names) > MAX_NAMES else ""
        try:
            self._show(title, f"From {', '.join(shown)}{more}", self.url)
        except NotificationError as error:
            logger.warning("no pop-up: %s", error)


def is_quiet(settings: HomeSettings, now: datetime) -> bool:
    start, end = settings.quiet_from, settings.quiet_to
    if start == end:
        return False
    return start <= now.hour < end if start < end else now.hour >= start or now.hour < end
