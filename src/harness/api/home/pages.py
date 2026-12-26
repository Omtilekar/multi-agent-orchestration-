"""The pages of the home page. All text on them goes through `element`, which escapes it."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from harness.agents.critic import DOUBTFUL_NOTE
from harness.agents.meetings import meeting_key, meeting_title
from harness.agents.reply import WITHHELD_NOTE, draft_notes, is_withheld
from harness.agents.sorting import due_day
from harness.api.dashboard.html import Child, Markup, element, multiline
from harness.api.github_page import describe, sections
from harness.api.home.approve_page import may_send, review_part, sent_part
from harness.api.home.calendar_page import (
    events_by_day,
    hours,
    meeting_part,
    nothing_planned,
    when,
)
from harness.api.home.desk import CALENDAR_DAYS, Desk, Reply, Slot
from harness.api.home.parts import clock, day_name, moment
from harness.connectors.gmail.tools import why_withheld
from harness.memory.notes import about
from harness.memory.people import is_one_of, split_sender
from harness.schemas import (
    MAX_GOAL_CHARS,
    MAX_NOTE_CHARS,
    Card,
    ConversationKind,
    Email,
    EmailCategory,
    EmailItem,
    EmailSummary,
    FoundMeetings,
    Headline,
    NewsSummary,
    SenderKind,
    SlackConversation,
    SlackMessage,
    Verdict,
)
from harness.schemas.settings import MAX_PEOPLE

type AnySlot = Slot[Any]

RELOAD_WHILE_BUSY_S = 2
RELOAD_S = 300
MAX_HOME_MAILS = 8
MAX_HOME_NEWS = 4
MAX_HOME_GITHUB = 3
MAX_HOME_SLACK = 2
MAX_HOME_EVENTS = 3
MAX_SHOWN_MESSAGES = 5
MAX_MESSAGE_CHARS = 600
MAX_TAG_CHARS = 18
AGENTS_PATH = "/agents"
SEARCH_PATH = "/search"
TALK_PATH = "/talk"
IMPORTANT_PERSON = "Important person"
MARKED = "You marked it"
ALIKE = "Like one you marked"
REPLY_FORM = "reply"
"""The other buttons of an open mail send this form, so that a reload does not lose what is typed in it."""
LEARNS_NOTE = (
    "When you copy or send it, the draft and your changes are saved on this PC, so that later drafts sound more like you."
    " You can switch that off in Profile."
)
_RATINGS = {
    Verdict.GOOD: "Good",
    Verdict.TOO_LONG: "Too long",
    Verdict.TOO_SHORT: "Too short",
    Verdict.WRONG: "Wrong",
}

CARD_NAMES = {
    Card.MAILS: "Mails",
    Card.NEWS: "AI news",
    Card.GITHUB: "GitHub",
    Card.SLACK: "Slack",
    Card.CALENDAR: "Calendar",
}
_IMPORTANT = {EmailCategory.URGENT: "Urgent", EmailCategory.REPLY: "Needs a reply"}
_ICONS = {
    "mail": "M5 4.500h14a2.5 2.5 0 0 1 2.5 2.500v10a2.5 2.5 0 0 1-2.5 2.500H5A2.5 2.5 0 0 1 2.5 17V7A2.5 2.5 0 0 1 5 4.500zM3 6.500l9 7 9-7",
    "news": "M4 4.500h12.500v15H6a2 2 0 0 1-2-2zM16.5 9H20v8.500a2 2 0 0 1-3.5 1.300M7 8.500h6.500M7 12h6.500M7 15.500h4",
    "github": "M8.8 5a2.3 2.3 0 1 1-4.6 0 2.3 2.3 0 0 1 4.6 0zM8.8 19a2.3 2.3 0 1 1-4.6 0 2.3 2.3 0 0 1 4.6 0z"
    "M19.8 8a2.3 2.3 0 1 1-4.6 0 2.3 2.3 0 0 1 4.6 0zM6.5 7.300v9.400M17.5 10.300c0 4.5-8 3-10.5 6.7",
    "slack": "M9.5 3.500l-2 17M16.5 3.500l-2 17M4 9h17M3 15h17",
    "calendar": "M5.5 5.500h13a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2v-11a2 2 0 0 1 2-2zM3.5 10h17M8 3.500v4M16 3.500v4",
    "copy": "M10.5 8.500h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-8a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2zM15.5 8.500v-3a2 2 0 0 0-2-2h-8a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h3",
    "star": "M12 3l2.8 5.800 6.200.8-4.600 4.400 1.200 6.300L12 17.200l-5.600 3.100 1.200-6.300L3 9.600l6.200-.8z",
    "check": "M5.5 12.500l4.500 4.500 8.500-10",
    "close": "M5.5 5.500l13 13M18.5 5.500l-13 13",
}


@dataclass(frozen=True)
class Frame:
    """The menu around every page."""

    desk: Desk
    now: datetime
    current: str | None
    """The address of the page in the menu."""
    made_up: bool = False
    notice: Markup | None = None
    """Something that the user should do, above the page."""

    def page(
        self,
        title: str,
        *content: Child,
        reload_after: int | None = None,
        over: Markup | None = None,
        close: str = "/",
        style: str | None = None,
    ) -> str:
        """`title` is saved in the browser history, so never put anything of the user's in it. `over` lies
        on top of the page, and a click beside it leads to `close`. `style` is one more style sheet."""
        important = len(important_ids(self.desk))
        links = []
        cards = {f"/{card}": CARD_NAMES[card] for card in self.desk.settings.cards}
        agents = {AGENTS_PATH: "Agents"} if self.desk.technical.on else {}
        search = {SEARCH_PATH: "Search"} if self.desk.finder else {}
        talk = {TALK_PATH: "Talk"} if self.desk.talker else {}
        pages = {"/": "Home", **talk, **search, **cards, **agents, "/profile": "Profile"}
        for url, name in pages.items():
            count = element("b", str(important), class_="count") if important else None
            links.append(
                element(
                    "a",
                    name,
                    count if url == "/mails" else None,
                    href=url,
                    aria_current="page" if url == self.current else None,
                )
            )
        updated = self.desk.updated_at
        here = self.current if self.current in ("/", *talk, *search, *cards, *agents) else "/"
        menu = element(
            "header",
            element("a", "My day", href="/", class_="brand"),
            element("nav", *links, aria_label="Pages"),
            element("span", "Made-up data", class_="made-up") if self.made_up else None,
            element("span", f"Updated {clock(updated)}", class_="quiet") if updated else None,
            refresh_button("Refresh all", here),
        )
        # While something lies on top, the page below cannot be clicked or read out.
        page = element(
            "div", menu, element("main", self.notice, *content), inert="" if over else None
        )
        shade = element("a", href=close, class_="shade", tabindex=-1, aria_hidden="true")
        head = element(
            "head",
            element("meta", charset="utf-8"),
            element("meta", name="viewport", content="width=device-width, initial-scale=1"),
            # A browser that offers to translate a page sends its text to a cloud service.
            element("meta", name="google", content="notranslate"),
            element("meta", http_equiv="refresh", content=reload_after) if reload_after else None,
            element("title", f"{title} · My day"),
            element("link", rel="stylesheet", href="/home.css"),
            element("link", rel="stylesheet", href=style) if style else None,
        )
        body = element("body", page, *([shade, over] if over else []))
        theme = self.desk.settings.theme
        return "<!doctype html>\n" + element(
            "html", head, body, lang="en", translate="no", class_=theme
        )

    def message(self, title: str, text: str) -> str:
        return self.page(title, element("h1", title), element("p", text))


@dataclass(frozen=True)
class OpenMail:
    email: Email
    summary: Slot[EmailSummary] | None
    """None if no model may read the email."""
    reply: Reply
    meetings: Slot[FoundMeetings] | None
    """None if nothing can be added to the calendar."""
    can_copy: bool
    slide_in: bool
    """Only the first time, or it would move again whenever the page is reloaded."""
    below: Sequence[Child] | None = None
    """The page that it was opened from, if that is neither the start nor the list of mails."""


# ---------------------------------------------------------------- pages


def home_page(frame: Frame) -> str:
    desk = frame.desk
    slots: list[AnySlot] = [desk.mails, desk.sorting, desk.headlines, desk.github, desk.slack]
    slots += [desk.agenda, desk.looking]
    reload_after = _reload(slots)  # first, or a part that ends meanwhile would not show up
    return frame.page("Home", *_home(frame), reload_after=reload_after)


def mails_page(frame: Frame) -> str:
    slots: list[AnySlot] = [frame.desk.mails, frame.desk.sorting]
    reload_after = _reload(slots)
    return frame.page("Mails", *_mails(frame), reload_after=reload_after)


def mail_page(frame: Frame, view: OpenMail) -> str:
    """The open email in a panel, over the page that it was opened from."""
    from_mails = frame.current == "/mails"
    below = view.below or (_mails(frame) if from_mails else _home(frame))
    slots: list[AnySlot] = [view.summary] if view.summary else []
    slots += [view.reply.slot, view.reply.sending] if view.summary else []
    slots.append(frame.desk.memo(view.email).slot)
    if view.meetings:
        times = view.meetings.value.times if view.meetings.value else []
        adding = [frame.desk.adding(meeting_key(view.email, time)).slot for time in times]
        slots += [view.meetings, *adding]
    busy = any(slot.busy for slot in slots)
    return frame.page(
        "Mail",
        *below,
        # Not otherwise: a reload would lose what the user is typing.
        reload_after=RELOAD_WHILE_BUSY_S if busy else None,
        over=_panel(frame, view, from_page(frame.current)),
        close=frame.current or "/",
    )


def from_page(current: str | None) -> str:
    """The end of the address of an open mail, which says what lies below it."""
    return f"?from={current[1:]}" if current in ("/mails", SEARCH_PATH) else ""


def news_page(frame: Frame, opened: Headline | None = None) -> str:
    desk, content = frame.desk, list[Child]()
    found = desk.headlines.value
    summary = desk.article(opened) if opened else None
    slots: list[AnySlot] = [desk.headlines, *([summary] if summary else [])]
    reload_after = _reload(slots)
    if opened and summary:
        content.append(_open_headline(frame, opened, summary))
    for item in found.headlines if found else []:
        if opened is None or item.id != opened.id:
            link = element("a", "Show summary", href=f"/news/{desk.key(item.id)}", class_="more")
            content.append(
                element(
                    "article",
                    element("h2", item.title),
                    element("p", f"{item.source}, {moment(item.published_at, frame.now)}"),
                    link,
                    class_="card story",
                )
            )
    count = f"{len(found.headlines)} from the last 7 days" if found else None
    return frame.page(
        "AI news",
        _tab_title(frame, Card.NEWS, count),
        _state(frame, Card.NEWS, "Getting the headlines...", "No AI news found.", bool(content)),
        element("div", *content, class_="stories"),
        _failed_sources(frame),
        reload_after=reload_after,
    )


def github_page(frame: Frame) -> str:
    slot, content = frame.desk.github, list[Child]()
    reload_after = _reload([slot])
    if slot.value:
        for name, items in sections(slot.value):
            rows = []
            for item in items:
                subject, details = describe(item, frame.now)
                rows.append(_row(subject, details, item.url))
            content.append(element("section", element("h2", name), *rows, class_="card"))
        content += [element("p", f"{text}.", class_="problem") for text in slot.value.problems]
    since = f"Since {_lower(moment(slot.value.since, frame.now))}" if slot.value else None
    return frame.page(
        "GitHub",
        _tab_title(frame, Card.GITHUB, since),
        _state(frame, Card.GITHUB, "Asking GitHub...", "Nothing new on GitHub.", bool(content)),
        element("div", *content, class_="columns"),
        reload_after=reload_after,
    )


def slack_page(frame: Frame) -> str:
    slot, content, days = frame.desk.slack, list[Child](), frame.desk.settings.days
    reload_after = _reload([slot])
    for conversation in _conversations(frame):
        messages = [
            element(
                "li",
                element("b", "You" if message.from_user else message.author),
                element("small", moment(message.sent_at, frame.now)),
                element("p", _message_text(message)),
            )
            for message in conversation.messages[-MAX_SHOWN_MESSAGES:]
        ]
        content.append(
            element(
                "section",
                element("h2", conversation_name(conversation), _for_you(frame, conversation)),
                element("ul", *messages, class_="messages"),
                class_="card",
            )
        )
    if slot.value and slot.value.not_read:
        text = f"Not read, or only in part: {slot.value.not_read} more conversations."
        content.append(element("p", text, class_="problem"))
    return frame.page(
        "Slack",
        _tab_title(frame, Card.SLACK, period(days)),
        _state(
            frame,
            Card.SLACK,
            "Reading Slack...",
            f"No messages: {_lower(period(days))}.",
            bool(content),
        ),
        element("div", *content, class_="columns"),
        reload_after=reload_after,
    )


def calendar_page(frame: Frame) -> str:
    desk, content = frame.desk, list[Child]()
    reload_after = _reload([desk.agenda, desk.looking])
    if rows := _found_rows(frame):
        name = element("h2", "Found in your mail", element("span", "Not added yet", class_="tag"))
        content.append(element("section", name, *rows, class_="card"))
    agenda = desk.agenda.value
    for day, events in events_by_day(agenda.events, frame.now.date()).items() if agenda else []:
        rows = []
        for event in events:
            details = ", ".join(part for part in (hours(event), event.place) if part)
            rows.append(_row(event.title or "No title", details, event.url))
        content.append(
            element("section", element("h2", day_name(day, frame.now.date())), *rows, class_="card")
        )
    if agenda and agenda.more:
        content.append(element("p", "There are more events than fit here.", class_="problem"))
    return frame.page(
        "Calendar",
        _tab_title(frame, Card.CALENDAR, f"The next {CALENDAR_DAYS} days"),
        _state(frame, Card.CALENDAR, "Reading your calendar...", nothing_planned(), bool(content)),
        element("div", *content, class_="columns"),
        reload_after=reload_after,
    )


LISTS: dict[str, Callable[[Frame], str]] = {
    "": home_page,
    "mails": mails_page,
    "news": news_page,
    "github": github_page,
    "slack": slack_page,
    "calendar": calendar_page,
}


# ---------------------------------------------------------------- home


def _home(frame: Frame) -> list[Child]:
    hour, cards = frame.now.hour, frame.desk.settings.cards
    part = "morning" if 4 <= hour < 12 else "afternoon" if 12 <= hour < 18 else "evening"
    name = f", {frame.desk.settings.name}" if frame.desk.settings.name else ""
    today = f"{frame.now:%A, %B} {frame.now.day}"
    return [
        title(f"Good {part}{name}", today),
        element(
            "div",
            *(_CARDS[card](frame) for card in cards),
            class_="home" if cards == tuple(Card) else "home some",
        ),
    ]


def _mail_card(frame: Frame) -> Markup:
    desk = frame.desk
    mails, others = _mails_in_order(desk)
    important = len(important_ids(desk))
    badge = element("b", f"{important} important", class_="count") if important else None
    more = len(mails) - MAX_HOME_MAILS + len(others)
    return element(
        "section",
        _card_title("mail", "Mails", "/mails", badge),
        _state(
            frame,
            Card.MAILS,
            "Getting your mail...",
            f"No mail: {_lower(period(desk.settings.days))}.",
            bool(mails),
        ),
        *(_mail_row(frame, email, "") for email in mails[:MAX_HOME_MAILS]),
        _sorting_note(desk),
        element("a", "See all mails", href="/mails", class_="more") if more > 0 else None,
        class_="card mail",
    )


def _news_card(frame: Frame) -> Markup:
    slot = frame.desk.headlines
    found = slot.value.headlines if slot.value else []
    count = element("small", f"{len(found)} headlines") if found else None
    more = len(found) > MAX_HOME_NEWS
    return element(
        "section",
        _card_title("news", "AI news", "/news", count),
        _state(frame, Card.NEWS, "Getting the headlines...", "No AI news found.", bool(found)),
        *(
            _row(item.title, item.source, f"/news/{frame.desk.key(item.id)}")
            for item in found[:MAX_HOME_NEWS]
        ),
        element("a", f"See all {len(found)}", href="/news", class_="more") if more else None,
        class_="card news",
    )


def _github_card(frame: Frame) -> Markup:
    slot = frame.desk.github
    rows = []
    for name, items in sections(slot.value) if slot.value else []:
        for item in items:
            text, _ = describe(item, frame.now)
            rows.append(_row(text, f"{name}, {item.repo.split('/')[-1]}", item.url))
    more = len(rows) > MAX_HOME_GITHUB
    return element(
        "section",
        _card_title("github", "GitHub", "/github"),
        _state(frame, Card.GITHUB, "Asking GitHub...", "Nothing new.", bool(rows)),
        *rows[:MAX_HOME_GITHUB],
        element("a", f"See all {len(rows)}", href="/github", class_="more") if more else None,
        class_="card github",
    )


def _slack_card(frame: Frame) -> Markup:
    found = _conversations(frame)
    rows = [
        _row(_message_text(_main_message(item)), conversation_name(item), "/slack")
        for item in found[:MAX_HOME_SLACK]
    ]
    return element(
        "section",
        _card_title("slack", "Slack", "/slack"),
        _state(
            frame,
            Card.SLACK,
            "Reading Slack...",
            f"No messages: {_lower(period(frame.desk.settings.days))}.",
            bool(rows),
        ),
        *rows,
        class_="card slack",
    )


def _calendar_card(frame: Frame) -> Markup:
    agenda = frame.desk.agenda.value
    found = _found_rows(frame)
    events = agenda.events if agenda else []
    room = MAX_HOME_EVENTS - min(len(found), 1)
    rows = [
        _row(event.title or "No title", when(event, frame.now), "/calendar")
        for event in events[:room]
    ]
    more = len(events) > room or len(found) > 1
    return element(
        "section",
        _card_title("calendar", "Calendar", "/calendar"),
        _state(
            frame, Card.CALENDAR, "Reading your calendar...", nothing_planned(), bool(rows or found)
        ),
        *found[:1],
        *rows,
        element("a", "See all", href="/calendar", class_="more") if more else None,
        class_="card calendar",
    )


def _found_rows(frame: Frame) -> list[Markup]:
    """Meetings from mail that the user has not added. Each leads to the form in the mail."""
    return [
        element(
            "a",
            element("i", class_="dot", aria_hidden="true"),
            element(
                "span",
                element("b", meeting_title(email)),
                element(
                    "small",
                    f"{day_name(time.starts_at.astimezone().date(), frame.now.date())},"
                    f" {clock(time.starts_at)}",
                ),
            ),
            element("span", "Add?", class_="tag"),
            href=f"/mail/{frame.desk.key(email.id)}",
            class_="row important",
        )
        for email, time in frame.desk.found_meetings()
    ]


_CARDS: dict[Card, Callable[[Frame], Markup]] = {
    Card.MAILS: _mail_card,
    Card.NEWS: _news_card,
    Card.GITHUB: _github_card,
    Card.SLACK: _slack_card,
    Card.CALENDAR: _calendar_card,
}


# ---------------------------------------------------------------- mail


def important_mails(desk: Desk) -> dict[str, EmailItem]:
    """By the ID of the email. Empty until the email agent has sorted the mail."""
    found, result = desk.mails.value, desk.sorting.value
    if not found or not result:
        return {}
    there = {email.id for email in found.emails}
    marked = {**desk.alike, **desk.marks}
    there -= {i for i, said in marked.items() if said is Verdict.NOT_IMPORTANT}
    there -= desk.unconcerned - marked.keys()
    return {
        item.email_id: item
        for item in result.items
        if item.category in _IMPORTANT and item.email_id in there
    }


def important_ids(desk: Desk, people: Sequence[str] | None = None) -> set[str]:
    """Also mail of the people that the user named, whatever the email agent thinks of it."""
    emails = desk.mails.value.emails if desk.mails.value else []
    named = {email.id for email in emails if _is_from_important(desk, email, people)}
    return named | set(important_mails(desk))


def _is_from_important(desk: Desk, email: Email, people: Sequence[str] | None = None) -> bool:
    """Also if the user marked just this mail. Their word about one mail beats the list of people."""
    if said := desk.marks.get(email.id):
        return said is Verdict.IMPORTANT and _can_mark(desk, email)
    if desk.alike.get(email.id) is Verdict.IMPORTANT and _can_mark(desk, email):
        return True
    return (
        email.kind is not SenderKind.ADVERTISING
        and is_one_of(email.sender, desk.settings.important_people if people is None else people)
        and not desk.is_suspicious(email)
        and not is_withheld(email)  # last, because it reads the whole mail
    )


def _by_user(desk: Desk, email: Email) -> str:
    """Why a mail is important, if that comes from a mark of the user."""
    if email.id in desk.marks:
        return MARKED
    return ALIKE if desk.alike.get(email.id) is Verdict.IMPORTANT else ""


def _can_mark(desk: Desk, email: Email) -> bool:
    return (
        email.kind is not SenderKind.ADVERTISING
        and not is_withheld(email)
        and not desk.is_suspicious(email)
    )


def _mails_in_order(desk: Desk) -> tuple[list[Email], list[Email]]:
    """What matters first, then the newest. Adverts and junk apart."""
    if not desk.mails.value:
        return [], []
    important = important_mails(desk)
    items = desk.sorting.value.items if desk.sorting.value else []
    junk = {item.email_id for item in items if item.category is EmailCategory.JUNK}
    order, vips = list(_IMPORTANT), important_ids(desk)

    def rank(email: Email) -> int:
        item = important.get(email.id)
        if item:
            return order.index(item.category)
        return len(order) if email.id in vips else len(order) + 1

    emails = desk.mails.value.emails  # the newest first, and sorting keeps that
    others = [e for e in emails if e.kind is SenderKind.ADVERTISING or e.id in junk - vips]
    return sorted((e for e in emails if e not in others), key=rank), others


def _mails(frame: Frame) -> list[Child]:
    desk = frame.desk
    mails, others = _mails_in_order(desk)
    missed = len(desk.mails.value.not_loaded) if desk.mails.value else 0
    return [
        _tab_title(frame, Card.MAILS, period(desk.settings.days)),
        _state(
            frame,
            Card.MAILS,
            "Getting your mail...",
            f"No mail: {_lower(period(desk.settings.days))}.",
            bool(mails or others),
        ),
        _sorting_note(desk),
        element("section", *(_mail_row(frame, e, "?from=mails") for e in mails), class_="card")
        if mails
        else None,
        element(
            "section",
            element("h2", "Adverts"),
            *(_mail_row(frame, email, "?from=mails") for email in others),
            class_="card less",
        )
        if others
        else None,
        element("p", f"{missed} older mails are not shown.", class_="quiet") if missed else None,
    ]


def _mail_row(frame: Frame, email: Email, query: str) -> Markup:
    desk = frame.desk
    item = important_mails(desk).get(email.id)
    important = item is not None or _is_from_important(desk, email)
    if item:
        end = element("span", tag(item, email, frame.now), class_="tag")
    elif important:
        text = _by_user(desk, email) or IMPORTANT_PERSON
        end = element("span", text, class_="tag")
    elif desk.is_suspicious(email):
        end = element("span", "Suspicious", class_="tag")
    else:
        end = element("small", moment(email.received_at, frame.now))
    key, is_read = desk.key(email.id), desk.is_read(email)
    subject = email.subject or "No subject"
    box = element(
        "button",
        _icon("check") if is_read else None,
        type="submit",
        name="read",
        value="no"
        if is_read
        else "yes",  # what a click makes of it, so that a second one does no harm
        role="checkbox",
        aria_checked="true" if is_read else "false",
        aria_label=f"Read: {subject}",
        title="Mark as unread" if is_read else "Mark as read",
    )
    link = element(
        "a",
        _star() if important else element("i", class_="star"),
        element("span", element("b", subject), element("small", sender(email))),
        end,
        href=f"/mail/{key}{query}",
        class_="row important" if important else "row",
    )
    return element(
        "div",
        element("form", box, method="post", action=f"/mail/{key}/read{query}"),
        link,
        id=f"mail-{key}",
        class_="mail-row read" if is_read else "mail-row",
    )


def _star() -> Markup:
    return element("i", _icon("star"), class_="star", role="img", aria_label="Important")


def tag(item: EmailItem, email: Email, now: datetime) -> str:
    """Why the mail is important, as a label. Code works out the day, because "tomorrow" in a mail of
    yesterday is today."""
    words = " ".join((item.deadline or "").split())
    due = due_day(words, email.received_at.astimezone(now.tzinfo))
    if due is None:
        short = 0 < len(words) <= MAX_TAG_CHARS
        return words[0].upper() + words[1:] if short else _IMPORTANT[item.category]
    days = (due - now.date()).days
    if days < 0:
        return "Was due yesterday" if days == -1 else f"Was due {due:%A}"
    return {0: "Due today", 1: "Due tomorrow"}.get(days, f"Due {due:%A}")


def _sorting_note(desk: Desk) -> Markup | None:
    slot = desk.sorting
    if not desk.mails.value or not desk.mails.value.emails:
        return None
    if slot.busy:
        return element("p", "Looking for the important ones...", class_="working")
    if slot.problem:
        text = f"Not sorted by importance. {slot.problem}"
        return element("p", text, class_="problem")
    notes = list(slot.value.warnings) if slot.value else []
    if slot.value and slot.value.left_out:
        notes.append(f"Not sorted, because there was too much mail: {slot.value.left_out}.")
    return element("p", " ".join(notes), class_="problem") if notes else None


def _panel(frame: Frame, view: OpenMail, query: str) -> Markup:
    desk, email, reply = frame.desk, view.email, view.reply
    address = f"/mail/{desk.key(email.id)}"
    item = important_mails(desk).get(email.id)
    result = desk.sorting.value
    person = _is_from_important(desk, email)
    marked = email.id in desk.marks
    by_user = _by_user(desk, email) or "From a person you chose"
    why = _lower(tag(item, email, frame.now) if item else by_user)
    below = None
    if desk.alike.get(email.id):
        below = "Not important, like one you marked"
    elif email.id in desk.unconcerned and not marked:
        below = "Not important, because of what the AI remembers about you"
    content: list[Child] = [
        element(
            "div",
            element(
                "p",
                _star(),
                f"Important: {why}",
                class_="why",
            )
            if item or person
            else element("p", below, class_="quiet"),
            element("a", _icon("close"), href=frame.current, class_="close", aria_label="Close"),
            class_="top",
        ),
        element("h1", email.subject or "No subject", id="subject"),
        element("p", f"{sender(email)}, {moment(email.received_at, frame.now)}", class_="quiet"),
    ]
    trusted = split_sender(email.sender)[1]
    full = len(desk.settings.important_people) >= MAX_PEOPLE
    looking = view.meetings is not None and view.meetings.busy
    noting = desk.memo(email).slot.busy
    settled = desk.is_settled(email)  # then there is no form that could change the reply
    has_form = view.summary and not (
        view.summary.busy or view.reply.slot.busy or looking or noting or settled
    )
    form = REPLY_FORM if has_form else None
    choices = []
    if desk.settings.learn and _can_mark(desk, email) and (desk.sorting.value or marked):
        important = item is not None or person
        choices.append(
            element(
                "form",
                element(
                    "button",
                    "Not important" if important else "Mark as important",
                    type="submit",
                    name="important",
                    value="no" if important else "yes",
                    form=form,
                    formaction=f"{address}/mark{query}",
                ),
                method="post",
                action=f"{address}/mark{query}",
            )
        )
    if view.summary and trusted and not (person or full or desk.is_suspicious(email)):
        choices.append(
            element(
                "form",
                element(
                    "button",
                    f"Always mark mail from {trusted} as important",
                    type="submit",
                    form=form,
                    formaction=f"{address}/important{query}",
                ),
                method="post",
                action=f"{address}/important{query}",
            )
        )
    if form:  # Enter in the reply form presses its first button, which would be one of those below
        content.append(element("button", "Write", type="submit", form=form, hidden="hidden"))
    if choices:
        content.append(element("div", *choices, class_="always"))
    if view.summary is None:
        content.append(element("p", WITHHELD_NOTE, class_="problem"))
        content.append(element("p", why_withheld(email), class_="quiet"))
        return _aside(content, view)
    warnings = list(view.summary.value.warnings) if view.summary.value else []
    if result and email.id in result.doubtful:
        warnings.append(DOUBTFUL_NOTE)
    content.append(element("h2", "Summary"))
    deadline = (
        element("p", f'By when, in the mail: "{item.deadline}"') if item and item.deadline else None
    )
    if view.summary.value:
        content += [element("p", view.summary.value.text), deadline]
        content += [element("p", text, class_="problem") for text in dict.fromkeys(warnings)]
        if view.summary.busy:
            content.append(element("p", "Writing the summary again...", class_="working"))
        elif view.summary.problem:
            text = f"The summary could not be written again. {view.summary.problem}"
            content.append(element("p", text, class_="problem"))
        if desk.settings.learn and not view.summary.busy:
            action = f"{address}/rate{query}"
            content.append(_rating(frame, view, view.summary.value, action, form))
    elif view.summary.busy:
        first = " The AI is still sorting your mail, so this waits." if desk.sorting.busy else ""
        content.append(element("p", f"Reading the mail...{first}", class_="working"))
    else:
        again = element("button", "Try again", type="submit")
        content += [
            element("p", view.summary.problem, class_="problem"),
            element("form", again, method="post", action=f"{address}/again{query}"),
        ]
    waits = view.summary.busy or reply.slot.busy or noting  # else a reload would lose what is typed
    if view.meetings and view.meetings.value and not waits:
        action = f"{address}/meeting{query}"
        content += meeting_part(desk, email, view.meetings.value, action, frame.now)
    elif looking and not waits:
        content.append(element("p", "Looking for a meeting in the mail...", class_="working"))
    elif view.meetings and view.meetings.problem and not waits:
        text = f"The mail could not be searched for a meeting. {view.meetings.problem}"
        content.append(element("p", text, class_="problem"))
    if settled:
        waiting = desk.waiting_reply(email)
        content += (
            review_part(desk, email, reply, waiting, address, query)
            if waiting
            else sent_part(reply, made_up=frame.made_up)
        )
    elif reply.slot.busy:
        content += [
            element("h2", "Your reply"),
            element("p", "Writing...", class_="working"),
        ]
    elif not view.summary.busy and not looking and not noting:
        content.append(
            _reply_form(view, address, query, may_send(desk, email), desk.settings.learn)
        )
    if desk.takes_notes(email) and not settled:
        content.append(_notes_part(desk, email, address, query, form))
    return _aside(content, view)


def _notes_part(desk: Desk, email: Email, address: str, query: str, form: str | None) -> Markup:
    """What the AI remembers about the sender, and a field for more. The field is part of the reply form, so that no
    button loses what is typed. It is no input, because Enter in one would press the first button of that form."""
    memo = desk.memo(email)
    name, own_address = split_sender(email.sender)
    known = [element("li", note.text) for note in about(desk.notes.all(), email.sender)]
    content: list[Child] = [
        element("h2", element("label", f"Remember about {name or own_address}", for_="note")),
        element("ul", *known, class_="known") if known else None,
    ]
    if memo.slot.busy:
        content.append(element("p", "Reading the mail for a note...", class_="working"))
    elif form:
        field = element(
            "textarea",
            multiline(memo.text),
            id="note",
            name="note",
            form=form,
            rows=2,
            maxlength=MAX_NOTE_CHARS,
            placeholder="Such as: my landlord, likes short replies",
            autocomplete="off",
            spellcheck="false",
        )
        content += [
            element("p", memo.slot.problem, class_="problem") if memo.slot.problem else None,
            field,
            element(
                "div",
                element(
                    "button",
                    "Save note",
                    type="submit",
                    form=form,
                    formaction=f"{address}/note{query}",
                ),
                element(
                    "button",
                    "Suggest one",
                    type="submit",
                    form=form,
                    formaction=f"{address}/suggest{query}",
                )
                if desk.may_suggest(email)
                else None,
                element("a", "All notes", href="/profile/memory"),
                class_="always",
            ),
            element("p", memo.told, class_="note", role="status") if memo.told else None,
        ]
    return element("section", *content, class_="memo")


def _rating(
    frame: Frame, view: OpenMail, summary: EmailSummary, action: str, form: str | None
) -> Markup:
    said = frame.desk.rating(view.email, summary)
    return element(
        "form",
        element("span", "How is this summary?", class_="quiet"),
        *(
            element(
                "button",
                name,
                type="submit",
                name="verdict",
                value=verdict,
                form=form,
                formaction=action,
                aria_pressed="true" if verdict is said else "false",
            )
            for verdict, name in _RATINGS.items()
        ),
        method="post",
        action=action,
        class_="rating",
    )


def _aside(content: Sequence[Child], view: OpenMail) -> Markup:
    return element(
        "aside",
        *content,
        class_="panel slide" if view.slide_in else "panel",
        role="dialog",
        aria_modal="true",
        aria_labelledby="subject",
    )


def _reply_form(
    view: OpenMail, address: str, query: str, sending: bool | None, learn: bool
) -> Markup:
    """One form, so that a change to the draft is sent along with either button. The first button is the one
    that Enter presses. `sending` is None if nobody could get the reply from here, and False if it is not connected."""
    reply = view.reply
    draft = reply.slot.value
    hint = "shorter, or: more formal" if draft else "yes, but only after Friday"
    fields: list[Child] = [
        element(
            "h2",
            element(
                "label", "What should change?" if draft else "What do you want to say?", for_="wish"
            ),
        ),
        element(
            "div",
            element(
                "input",
                id="wish",
                name="wish",
                value=reply.wish or None,
                maxlength=MAX_GOAL_CHARS,
                placeholder=f"Such as: {hint}",
                autocomplete="off",
                spellcheck="false",  # some browsers send the text away to check it
            ),
            element(
                "button",
                "Change it" if draft else "Write reply",
                type="submit",
                class_="" if draft else "primary",
            ),
            class_="wish",
        ),
    ]
    if reply.slot.problem:
        fields.append(element("p", reply.slot.problem, class_="problem"))
    if draft:
        text = element(
            "textarea",
            multiline(reply.text),
            id="text",
            name="text",
            rows=min(16, 3 + reply.text.count("\n") + len(reply.text) // 60),
            autocomplete="off",
            spellcheck="false",
        )
        button = element(
            "button",
            _icon("copy"),
            "Copy reply",
            type="submit",
            formaction=f"{address}/copy{query}",
            class_="" if sending else "primary",
        )
        check = element(
            "button",
            "Check and send",
            type="submit",
            formaction=f"{address}/check{query}",
            class_="primary",
        )
        connect = element("a", "Send replies from here", href="/profile/sending")
        by_hand = "To copy, select the text and press Ctrl+C."
        fields += [
            element("h2", element("label", "Your reply", for_="text")),
            element("p", f"You said: {reply.idea}", class_="quiet") if reply.idea else None,
            text,
            element("p", reply.sending.problem, class_="problem")
            if reply.sending.problem
            else None,
            element(
                "div",
                check if sending else None,
                button if view.can_copy else element("span", by_hand, class_="quiet"),
                element("span", reply.note, class_="note", role="status") if reply.note else None,
                connect if sending is False else None,
                class_="end",
            ),
            element(
                "div",
                *(element("p", note) for note in draft_notes(draft)),
                element("p", LEARNS_NOTE) if learn and view.can_copy else None,
                class_="notes",
            ),
        ]
    action = f"{address}/reply{query}"
    return element("form", *fields, method="post", action=action, id=REPLY_FORM)


# ---------------------------------------------------------------- news and Slack


def _open_headline(frame: Frame, item: Headline, slot: Slot[NewsSummary]) -> Markup:
    content: list[Child] = [
        element("p", f"{item.source}, {moment(item.published_at, frame.now)}", class_="by"),
        element("h1", item.title),
    ]
    if slot.value:
        content.append(element("p", slot.value.summary))
        if slot.value.points:
            content.append(element("ul", *(element("li", point) for point in slot.value.points)))
        if slot.value.maybe_partial:
            text = "The site gave only a short text, so this may miss most of the article."
            content.append(element("p", text, class_="by"))
        if slot.value.cut:
            text = "The article is long: only its first part was summed up."
            content.append(element("p", text, class_="by"))
        content += [element("p", note, class_="problem") for note in slot.value.notes]
        if slot.value.made_by:
            text = f"Sent outside: {slot.value.made_by} wrote this summary from the public article."
            content.append(element("p", text, class_="by"))
        elif slot.value.outside_problem:
            text = f"The outside AI did not write this: {slot.value.outside_problem}. The AI on this PC did."
            content.append(element("p", text, class_="by"))
    elif slot.busy:
        content.append(element("p", "Reading the article...", class_="working"))
    else:
        content.append(element("p", slot.problem, class_="problem"))
    again = None
    if slot.problem and not slot.value:
        button = element("button", "Try again", type="submit")
        action = f"/news/{frame.desk.key(item.id)}/again"
        again = element("form", button, method="post", action=action)
    opened = outside(item.url, "Open article", class_="button primary")
    closing = element("a", "Close summary", href="/news", class_="button")
    content.append(element("div", opened, again, closing, class_="end"))
    return element("article", *content, class_="card open")


def _failed_sources(frame: Frame) -> Markup | None:
    found = frame.desk.headlines.value
    if not found or not found.failed_sources:
        return None
    return element("p", f"Could not read: {', '.join(found.failed_sources)}.", class_="quiet")


def _conversations(frame: Frame) -> list[SlackConversation]:
    """What waits for the user first, then the newest."""
    found = frame.desk.slack.value
    people = frame.desk.settings.important_people
    return sorted(found.conversations, key=lambda c: not waits(c, people)) if found else []


def waits(conversation: SlackConversation, people: Sequence[str] = ()) -> bool:
    return newest_for_user(conversation, people) is not None


def newest_for_user(
    conversation: SlackConversation, people: Sequence[str] = ()
) -> SlackMessage | None:
    """The newest message to the user, that names them, or by one of `people`. None if the user has written since."""
    for message in reversed(conversation.messages):
        if message.from_user:
            return None
        if conversation.direct or message.mentions_user or is_one_of(message.author, people):
            return message
    return None


def _main_message(conversation: SlackConversation) -> SlackMessage:
    """The newest one that names the user, or else the newest."""
    named = [message for message in conversation.messages if message.mentions_user]
    return named[-1] if named and waits(conversation) else conversation.messages[-1]


def conversation_name(conversation: SlackConversation) -> str:
    thread = " (thread)" if conversation.kind is ConversationKind.THREAD else ""
    return f"{conversation.name}{thread}"


def _for_you(frame: Frame, conversation: SlackConversation) -> Markup | None:
    people = frame.desk.settings.important_people
    return element("span", "For you", class_="tag") if waits(conversation, people) else None


def _message_text(message: SlackMessage) -> str:
    text = " ".join(message.text.split())
    return text if len(text) <= MAX_MESSAGE_CHARS else f"{text[:MAX_MESSAGE_CHARS]}..."


# ---------------------------------------------------------------- small parts


def title(name: str, about: str | None = None) -> Markup:
    small = element("span", about, class_="quiet") if about else None
    return element("div", element("h1", name), small, class_="title")


def _tab_title(frame: Frame, card: Card, about: str | None = None) -> Markup:
    """With a button that gets only this part again."""
    updated = frame.desk.slot(card).updated_at
    parts = [about, f"updated {clock(updated)}" if updated else None]
    text = ", ".join(part for part in parts if part)
    return element(
        "div",
        element("h1", CARD_NAMES[card]),
        element("span", text[:1].upper() + text[1:], class_="quiet") if text else None,
        refresh_button(f"Refresh {CARD_NAMES[card]}", f"/{card}", card),
        class_="title tab",
    )


def refresh_button(text: str, back: str, card: Card | None = None) -> Markup:
    """Leads back to the page that it is on."""
    return element(
        "form",
        element("input", type="hidden", name="back", value=back),
        element("input", type="hidden", name="card", value=card) if card else None,
        element("button", text, type="submit", class_="plain"),
        method="post",
        action="/refresh",
    )


def period(days: int) -> str:
    return "Today" if days == 1 else f"The last {days} days"


def _card_title(icon: str, name: str, url: str, end: Markup | None = None) -> Markup:
    return element("h2", _icon(icon), element("a", name, href=url), end)


def _row(title: str, details: str, url: str) -> Markup:
    text = element("span", element("b", title), element("small", details))
    if url.startswith("/"):
        return element("a", text, href=url, class_="row")
    return outside(url, text, class_="row")


def outside(url: str, content: Child, class_: str) -> Markup:
    """A link that leaves this PC, in a new tab. The site is not told where the visitor came from."""
    if not url.startswith("https://"):
        return element("span", content, class_=class_)
    return element(
        "a", content, href=url, target="_blank", rel="noopener noreferrer", class_=class_
    )


def _state(
    frame: Frame, card: Card, waiting: str, nothing: str, has_content: bool
) -> Markup | None:
    """Says why a part is empty or old. None if there is nothing to say."""
    slot, account = frame.desk.slot(card), frame.desk.accounts.get(card)
    if slot.needs_sign_in and account:
        text = f"The sign-in to {account.name} has ended." if has_content else str(slot.problem)
        return element(
            "div",
            element("p", text),
            element(
                "a",
                f"Connect {account.name}",
                href=f"/profile/{account.address}",
                class_="button primary",
            ),
            class_="connect",
        )
    if slot.problem:
        old = " What you see is from before." if has_content else ""
        return element("p", f"{slot.problem}{old}", class_="problem")
    if has_content:
        return None
    if slot.busy or slot.value is None:
        return element("p", waiting, class_="working")
    return element("p", nothing, class_="quiet")


def _reload(slots: Sequence[AnySlot]) -> int:
    return RELOAD_WHILE_BUSY_S if any(slot.busy for slot in slots) else RELOAD_S


def _icon(name: str) -> Markup:
    path = element("path", d=_ICONS[name])
    return element("svg", path, viewBox="0 0 24 24", aria_hidden="true")


def _lower(text: str) -> str:
    return text[0].lower() + text[1:]


def sender(email: Email) -> str:
    name, address = split_sender(email.sender)
    return name or address
