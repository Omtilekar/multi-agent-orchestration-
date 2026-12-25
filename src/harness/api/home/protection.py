"""Shows what the guardrails stopped and why: a page of the Agents tab, and in plain words a card in Profile."""

from __future__ import annotations

import logging
import sqlite3
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

from harness.api.dashboard import pages as lists
from harness.api.dashboard.html import Child, Markup, element, join
from harness.api.dashboard.layout import Shell, agent_name, badge, count, moment
from harness.api.home.pages import AGENTS_PATH, title
from harness.core.guard import MAX_TOOL_CALLS, MAX_WORK_CALLS, MAX_WORK_S
from harness.core.rights import RIGHTS
from harness.schemas import CriticFlagKind, Email, FlagEntry
from harness.storage import Database, HistoryRepository

logger = logging.getLogger(__name__)

PAGE = "/protection"
PERIOD = timedelta(days=7)
MAX_LISTED = 30
_KINDS = {
    CriticFlagKind.WITHHELD: "Kept from the AI",
    CriticFlagKind.DOUBTFUL: "Marked as doubtful",
    CriticFlagKind.BLOCKED: "Stopped by a limit or a right",
}


def recently_stopped(history: HistoryRepository) -> list[FlagEntry]:
    return history.stopped(datetime.now().astimezone() - PERIOD)


def stopped_or_none(database: Database) -> list[FlagEntry] | None:
    """None if the records cannot be read right now, which is no reason to lose the page."""
    try:
        return recently_stopped(HistoryRepository(database))
    except sqlite3.OperationalError as error:
        logger.warning("the critic flags could not be read: %s", type(error).__name__)
        return None


def protection_page(
    shell: Shell, stopped: Sequence[FlagEntry], mails: Mapping[str, tuple[Email, str]]
) -> str:
    """`mails` are those on the home page by their ID, with the address of each."""
    counts = Counter(entry.flag.kind for entry in stopped)
    rows: list[lists.Row] = [
        (
            moment(entry.flag.created_at),
            badge(entry.flag.kind),
            element("a", entry.flag.detail, href=lists.run_url(shell, entry.flag.run_id)),
            _source(entry, mails),
        )
        for entry in stopped[:MAX_LISTED]
    ]
    rights: list[lists.Row] = [
        (
            element("b", agent_name(name)),
            given.reads,
            join(*(element("code", tool) for tool in sorted(given.tools)))
            if given.tools
            else "None",
            "Nothing",
        )
        for name, given in RIGHTS.items()
    ]
    return shell.page(
        "Protection",
        PAGE,
        title("Protection", "What was stopped in the last 7 days"),
        element(
            "dl",
            *(
                element("div", element("dt", name), element("dd", str(counts[kind])))
                for kind, name in _KINDS.items()
            ),
            class_="figures small",
        ),
        element(
            "section",
            element("h2", "What was stopped, and why"),
            lists.table(["Time", "Kind", "Why", "Where"], rows)
            if rows
            else element("p", "Nothing was stopped.", class_="empty"),
            class_="card",
        ),
        element(
            "section",
            element("h2", "What each agent may do"),
            lists.table(["Agent", "Gets to see", "Tools", "Can change"], rights),
            class_="card",
        ),
        element(
            "section",
            element("h2", "Limits"),
            element(
                "ul",
                element(
                    "li",
                    f"At most {MAX_TOOL_CALLS} tool calls each time an agent tries to answer, none twice",
                ),
                element(
                    "li",
                    f"At most {MAX_WORK_CALLS} model calls, or {MAX_WORK_S // 60} minutes of the model, for the work of one agent and its critic",
                ),
                element("li", "No links in what the AI writes. Reply drafts say if they have one"),
            ),
            class_="card",
        ),
    )


def _source(entry: FlagEntry, mails: Mapping[str, tuple[Email, str]]) -> Child:
    own_id = entry.flag.email_id
    if own_id and own_id in mails:
        email, address = mails[own_id]
        return join(
            element("a", email.subject or "No subject", href=address),
            element("small", email.sender),
        )
    if entry.email:
        return join(entry.email.subject, element("small", entry.email.sender))
    return element("small", f"ID {own_id}") if own_id else "-"


def protection_card(stopped: Sequence[FlagEntry] | None, *, technical: bool) -> Markup:
    """No numbers of the technical kind in the simple mode: a user can do nothing about those."""
    counts = Counter(entry.flag.kind for entry in stopped or ())
    withheld, doubtful = counts[CriticFlagKind.WITHHELD], counts[CriticFlagKind.DOUBTFUL]
    news = (
        f"In the last 7 days, {count(withheld, 'message')} with a hidden or open order to an AI"
        f" {'was' if withheld == 1 else 'were'} kept from the AI."
        if withheld
        else "In the last 7 days, no message tried to trick the AI in a way that this app knows."
    )
    if stopped is None:
        news = "What was stopped lately cannot be read at the moment."
    if doubtful:
        news += f" {count(doubtful, 'more message')} looked odd. {'It has' if doubtful == 1 else 'They have'} a note."
    return element(
        "section",
        element("h2", "Protection"),
        element(
            "p",
            "Some people write messages that try to trick an AI. The AI in this app cannot send, change or delete"
            " anything, so a trick can at worst spoil what it writes. Messages that are known tricks are not shown to it.",
        ),
        element("p", news),
        element("a", "See what was stopped", href=AGENTS_PATH + PAGE, class_="more")
        if technical
        else None,
        class_="card",
        id="protection",
    )
