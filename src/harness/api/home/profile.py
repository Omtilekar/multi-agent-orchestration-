"""The Profile page: accounts and settings. Each account has a page of its own to connect it."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from pydantic import ValidationError

from harness.agents.lessons import describe
from harness.api.dashboard.html import Child, Markup, element, multiline
from harness.api.home.accounts import Account, Extra
from harness.api.home.memory import memory_card
from harness.api.home.outside import outside_card
from harness.api.home.pages import (
    CARD_NAMES,
    RELOAD_WHILE_BUSY_S,
    Frame,
    outside,
    title,
)
from harness.api.home.protection import protection_card
from harness.api.home.technical import mode_card, options_card
from harness.llm import LlmSettings
from harness.schemas import DAY_CHOICES, UPDATE_CHOICES, Card, FlagEntry, HomeSettings, Theme, Tone

_EVERY = {0: "Only when I press Refresh", 60: "Every hour"}
_THEMES = {Theme.LIGHT: "Light", Theme.DARK: "Dark", Theme.SYSTEM: "Same as Windows"}
_TONES = {
    Tone.AS_EMAIL: "Same as the mail",
    Tone.FORMAL: "Formal",
    Tone.FRIENDLY: "Friendly",
}
_DAYS = {1: "Today only", 7: "The last week"}


def read_settings(form: Mapping[str, str], old: HomeSettings) -> HomeSettings | None:
    """None if the form holds something that the page does not offer."""
    cards = [card for card in ordered_cards(old) if form.get(f"card_{card}")]
    if (up := form.get("up", "")) in cards and cards[0] != up:
        place = cards.index(Card(up))
        cards[place - 1 : place + 1] = [cards[place], cards[place - 1]]
    lines = (" ".join(line.split()) for line in form.get("people", "").splitlines())
    try:
        return HomeSettings(
            name=" ".join(form.get("name", "").split()),
            update_every_minutes=int(form.get("update", "")),
            days=int(form.get("days", "")),
            cards=tuple(cards),
            known_cards=tuple(Card),
            theme=Theme(form.get("theme", "")),
            tone=Tone(form.get("tone", "")),
            important_people=tuple(dict.fromkeys(line for line in lines if line)),
            learn="learn" in form,
            notify_mail="notify_mail" in form,
            notify_slack="notify_slack" in form,
            quiet_from=int(form.get("quiet_from", "")),
            quiet_to=int(form.get("quiet_to", "")),
        )
    except (ValueError, ValidationError):
        return None


def ordered_cards(settings: HomeSettings) -> list[Card]:
    """Those that are shown in their order, then the others."""
    return [*settings.cards, *(card for card in Card if card not in settings.cards)]


@dataclass(frozen=True)
class Startup:
    """The choice to open the app when Windows starts. Windows keeps it, not our settings."""

    is_on: Callable[[], bool]
    set: Callable[[bool], None]


def profile_page(
    frame: Frame,
    *,
    saved: bool = False,
    note: str = "",
    can_notify: bool = False,
    llm: LlmSettings | None = None,
    startup: Startup | None = None,
    can_close: bool = False,
    model: str | None = None,
    stopped: Sequence[FlagEntry] | None = None,
) -> str:
    technical = frame.desk.technical
    accounts = element(
        "section",
        element("h2", "Your accounts"),
        *(_account_row(frame, account) for account in frame.desk.accounts.values()),
        element(
            "p",
            "This app reads. It adds a meeting to your calendar only when you click Add, and sends a reply only when you"
            " have checked it and say yes. No AI can do either. Your mail and messages stay on this PC, and so do"
            " your sign-ins.",
            class_="quiet",
        ),
        class_="card",
    )
    return frame.page(
        "Profile",
        title("Profile"),
        element("p", note, class_="note told", role="status") if note else None,
        element(
            "div",
            element(
                "div",
                accounts if frame.desk.accounts else None,
                mode_card(technical),
                options_card(llm, technical) if llm and technical.on else None,
                _app_card(startup, can_close, model) if startup or can_close or model else None,
                _notice_card() if can_notify else None,
                outside_card(frame.desk.outside) if frame.desk.outside else None,
                memory_card(frame.desk.notes),
                protection_card(stopped, technical=technical.on),
                _learned_card(frame),
                _data_card(),
                class_="column",
            ),
            element("section", _settings_form(frame, saved), class_="card", id="settings"),
            class_="profile",
        ),
    )


def _notice_card() -> Markup:
    return element(
        "section",
        element("h2", "Try a pop-up"),
        element(
            "p",
            "If nothing shows up, look in the Windows settings under System, Notifications: they must be on, and Do"
            " not disturb must be off.",
        ),
        element(
            "form",
            element("button", "Show a test pop-up", type="submit"),
            method="post",
            action="/profile/try-notice",
        ),
        class_="card",
    )


def _learned_card(frame: Frame) -> Markup:
    desk = frame.desk
    learned = describe(desk.feedback)
    if not desk.settings.learn:
        text = "Learning is switched off. Your earlier corrections are kept, but not used."
    elif learned:
        text = "From your corrections, and only on this PC:"
    else:
        text = (
            "Nothing yet. Say in an open mail whether it is important and how good its summary is, and correct reply"
            " drafts before you copy or send them. What you say counts for later mail too."
        )
    forget = element(
        "form",
        element("button", "Forget all of it", type="submit"),
        method="post",
        action="/profile/forget",
    )
    return element(
        "section",
        element("h2", "What the AI has learned"),
        element("p", text),
        element("ul", *(element("li", line) for line in learned)) if learned else None,
        forget if desk.feedback or not desk.settings.learn else None,
        class_="card",
        id="learned",
    )


def _data_card() -> Markup:
    return element(
        "section",
        element("h2", "Your data"),
        element(
            "p",
            "Mail and messages on these pages are forgotten when the app is closed. Past questions, briefings, chats,"
            " your corrections and records of what the app did are saved on this PC for a while, your notes in Memory until you delete them, and what Search needs until you switch it off.",
        ),
        element(
            "details",
            element("summary", "Delete what is saved"),
            element(
                "p",
                "This deletes all past questions, briefings, chats, corrections, records and the notes in Memory for good, and switches Search off."
                " Accounts and settings stay.",
            ),
            element(
                "form",
                element("button", "Delete for good", type="submit"),
                method="post",
                action="/profile/delete-records",
            ),
        ),
        class_="card",
    )


def _app_card(startup: Startup | None, can_close: bool, model: str | None) -> Markup:
    content: list[Child] = []
    if model:
        content.append(
            element(
                "div",
                element("p", f"AI on this PC: {model}"),
                element("a", "Manage the AI", href="/ai", class_="button"),
                class_="part",
            )
        )
    if startup:
        on = startup.is_on()
        button = "Don't open with Windows" if on else "Open with Windows"
        content.append(
            element(
                "form",
                element("p", f"My day {'opens' if on else 'does not open'} when Windows starts."),
                None if on else element("input", type="hidden", name="on", value="on"),
                element("button", button, type="submit"),
                method="post",
                action="/profile/startup",
            )
        )
    if can_close:
        content.append(
            element(
                "form",
                element("p", "It keeps running when you close this tab. The icon opens it again."),
                element("button", "Quit My day", type="submit"),
                method="post",
                action="/quit",
            )
        )
    return element("section", element("h2", "This app"), *content, class_="card this-app")


def _account_row(frame: Frame, account: Account) -> Markup:
    slot = frame.desk.slot(account.card)
    problem: str | None = None
    connected = False
    try:
        connected = account.is_connected()
    except Exception as error:
        problem = frame.desk.explain(error)
    if problem is None and connected and slot.needs_sign_in:
        problem = "The sign-in has ended."
    text = problem or ("Connected" if connected else "Not connected")
    link = "Manage" if connected and not problem else "Connect"
    return element(
        "div",
        element("span", element("b", account.name), element("small", account.about)),
        element("span", text, class_="state on" if connected and not problem else "state"),
        element(
            "a",
            link,
            href=f"/profile/{account.address}",
            class_="button plain",
            aria_label=f"{link} {account.name}",
        ),
        class_="row",
    )


def _settings_form(frame: Frame, saved: bool) -> Markup:
    now = frame.desk.settings
    every = {n: _EVERY.get(n) or _every(n) for n in UPDATE_CHOICES}
    days = {n: _DAYS.get(n) or f"The last {n} days" for n in DAY_CHOICES}
    hours = {hour: _hour(hour) for hour in range(24)}
    return element(
        "form",
        # Enter in a field presses the first button, and that must not be one that moves a card.
        element("button", "Save", type="submit", class_="enter", tabindex=-1, aria_hidden="true"),
        element(
            "h2",
            "Settings",
            element("span", "Saved", class_="tag", role="status") if saved else None,
        ),
        element("label", "Your name", for_="name"),
        element(
            "input",
            id="name",
            name="name",
            value=now.name,
            maxlength=40,
            autocomplete="off",
            spellcheck="false",
        ),
        element("label", "Update automatically", for_="update"),
        _select("update", every, now.update_every_minutes),
        element("label", "Show mail and Slack messages of", for_="days"),
        _select("days", days, now.days),
        element("label", "Colors", for_="theme"),
        _select("theme", _THEMES, now.theme),
        element("label", "Tone of new reply drafts", for_="tone"),
        _select("tone", _TONES, now.tone),
        _check("learn", "Learn from my corrections", now.learn),
        element("h2", "Important people"),
        element(
            "label",
            "Their mail and Slack messages always count as important",
            for_="people",
        ),
        element(
            "textarea",
            multiline("\n".join(now.important_people)),
            id="people",
            name="people",
            rows=max(3, len(now.important_people) + 1),
            placeholder="One per line, such as: Ada Lovelace",
            autocomplete="off",
            spellcheck="false",
            aria_describedby="people-help",
        ),
        element(
            "p",
            "A name, an address, or @school.edu for everyone there. An address is safer, because anyone can use a name.",
            class_="quiet",
            id="people-help",
        ),
        element("h2", "Pop-ups"),
        _check("notify_mail", "New important mail", now.notify_mail),
        _check("notify_slack", "Slack messages for you", now.notify_slack),
        element(
            "div",
            element(
                "div",
                element("label", "Quiet from", for_="quiet_from"),
                _select("quiet_from", hours, now.quiet_from),
            ),
            element(
                "div",
                element("label", "until", for_="quiet_to"),
                _select("quiet_to", hours, now.quiet_to),
            ),
            class_="pair",
        ),
        element("p", "Choose the same hour twice for no quiet hours.", class_="quiet"),
        element("h2", "Cards"),
        *(_card_row(card, now) for card in ordered_cards(now)),
        element(
            "div",
            element("button", "Save", type="submit", class_="primary"),
            class_="end",
        ),
        method="post",
        action="/profile",
        class_="settings",
    )


def _card_row(card: Card, settings: HomeSettings) -> Markup:
    movable = card in settings.cards[1:]
    up = element(
        "button",
        "Move up",
        type="submit",
        name="up",
        value=card,
        class_="plain",
        aria_label=f"Move {CARD_NAMES[card]} up",
    )
    return element(
        "div",
        _check(f"card_{card}", CARD_NAMES[card], card in settings.cards),
        up if movable else None,
        class_="card-row",
    )


def _check(name: str, text: str, on: bool) -> Markup:
    box = element("input", type="checkbox", name=name, value="on", checked="" if on else None)
    return element("label", box, text, class_="check")


def _hour(hour: int) -> str:
    return f"{(hour - 1) % 12 + 1} {'AM' if hour < 12 else 'PM'}"


def _every(minutes: int) -> str:
    return f"Every {minutes} minutes" if minutes < 60 else f"Every {minutes // 60} hours"


def _select[T: (int, Theme, Tone)](name: str, choices: Mapping[T, str], chosen: T) -> Markup:
    return element(
        "select",
        *(
            element("option", text, value=value, selected="" if value == chosen else None)
            for value, text in choices.items()
        ),
        id=name,
        name=name,
    )


def account_page(frame: Frame, account: Account) -> str:
    desk = frame.desk
    connection = desk.connections[account.card]
    busy = connection.slot.busy  # first, or an end in between would not show up
    address = f"/profile/{account.address}"
    content: list[Child] = [element("p", account.about)]
    problem = connection.slot.problem
    connected = needs_setup = False
    try:
        connected, needs_setup = account.is_connected(), account.needs_setup()
    except Exception as error:
        problem = problem or desk.explain(error)
    ended = connected and not busy and desk.slot(account.card).needs_sign_in
    if connection.slot.value and not ended:
        content.append(element("p", f"Connected as {connection.slot.value}.", class_="note"))
    elif connected and not busy:
        text = "The sign-in has ended. Connect again." if ended else "Connected."
        content.append(element("p", text, class_="problem" if ended else "note"))
    if connection.note:
        content.append(element("p", connection.note, class_="note"))
    if problem:
        content.append(element("p", problem, class_="problem"))
    if busy:
        content.append(element("p", f"Waiting for {account.name}...", class_="working"))
        if connection.link:
            content += [
                element("p", "Sign in, in the tab that has just opened. Then come back here."),
                outside(connection.link, "No new tab? Open it here", class_="button"),
                element(
                    "form",
                    element("button", "Cancel", type="submit"),
                    method="post",
                    action=f"{address}/cancel",
                ),
            ]
    elif connected:
        content += [
            element(
                "details",
                element("summary", "Connect again"),
                element(
                    "p",
                    "For another account, disconnect this one first. That also ends its old sign-in.",
                ),
                _connect_form(account, address, needs_setup),
            ),
            element(
                "details",
                element("summary", "Disconnect"),
                element(
                    "p",
                    "This deletes the sign-in from this PC. Replies that you have sent stay sent."
                    if account.card is Extra.SENDING
                    else "This deletes the sign-in from this PC and takes its content off this page, with any reply"
                    " drafts. To connect again, you may need the steps from the start.",
                ),
                element(
                    "form",
                    element("button", f"Disconnect {account.name}", type="submit"),
                    method="post",
                    action=f"{address}/disconnect",
                ),
            ),
        ]
    else:
        content.append(_connect_form(account, address, needs_setup))
    if account.end_url and not busy:
        text = f"See what has access at {account.name}"
        content.append(outside(account.end_url, text, class_="more"))
    return frame.page(
        "Account",
        element("a", "Back to Profile", href="/profile", class_="back"),
        title(account.name),
        element("section", *content, class_="card account"),
        # Not otherwise: a reload would lose what the user is filling in.
        reload_after=RELOAD_WHILE_BUSY_S if busy else None,
    )


def _connect_form(account: Account, address: str, needs_setup: bool) -> Markup:
    fields: list[Child] = []
    if to_do := account.steps if needs_setup else account.short_steps:
        steps = [
            element(
                "li",
                element("p", step.text),
                outside(step.url, step.link, class_="button plain") if step.link else None,
            )
            for step in to_do
        ]
        fields.append(element("ol", *steps))
    if needs_setup:
        fields += [
            element("label", account.field, for_="value"),
            element(
                "input",
                id="value",
                name="value",
                required="",
                type="file" if account.is_file else "text",
                accept=".json" if account.is_file else None,
                # Not a password field: browsers offer to save those, and may copy them to a cloud account.
                class_="secret" if account.is_secret else None,
                autocomplete="off",
                spellcheck="false",
            ),
        ]
    return element(
        "form",
        *fields,
        element(
            "div", element("button", account.button, type="submit", class_="primary"), class_="end"
        ),
        method="post",
        action=f"{address}/connect",
        enctype="multipart/form-data" if account.is_file else None,
        class_="settings",
    )
