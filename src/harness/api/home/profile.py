"""The Profile page: accounts and settings. Each account has a page of its own to connect it."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from pydantic import ValidationError

from harness.api.dashboard.html import Child, Markup, element
from harness.api.home.accounts import Account
from harness.api.home.pages import (
    CARD_NAMES,
    RELOAD_WHILE_BUSY_S,
    Frame,
    outside,
    title,
)
from harness.schemas import DAY_CHOICES, UPDATE_CHOICES, Card, HomeSettings

_EVERY = {0: "Only when I press Refresh", 60: "Every hour"}
_DAYS = {1: "Today only", 7: "The last week"}


def read_settings(form: Mapping[str, str]) -> HomeSettings | None:
    """None if the form holds something that the page does not offer."""
    try:
        return HomeSettings(
            name=" ".join(form.get("name", "").split()),
            update_every_minutes=int(form.get("update", "")),
            days=int(form.get("days", "")),
            cards=tuple(card for card in Card if form.get(f"card_{card}")),
            known_cards=tuple(Card),
        )
    except (ValueError, ValidationError):
        return None


@dataclass(frozen=True)
class Startup:
    """The choice to open the app when Windows starts. Windows keeps it, not our settings."""

    is_on: Callable[[], bool]
    set: Callable[[bool], None]


def profile_page(
    frame: Frame,
    *,
    saved: bool = False,
    startup: Startup | None = None,
    can_close: bool = False,
    model: str | None = None,
) -> str:
    accounts = element(
        "section",
        element("h2", "Your accounts"),
        *(_account_row(frame, account) for account in frame.desk.accounts.values()),
        element(
            "p",
            "This app only reads, and adds a meeting to your calendar when you click Add. Your mail and messages"
            " stay on this PC, and so do your sign-ins.",
            class_="quiet",
        ),
        class_="card",
    )
    return frame.page(
        "Profile",
        title("Profile"),
        element(
            "div",
            element(
                "div",
                accounts if frame.desk.accounts else None,
                _app_card(startup, can_close, model) if startup or can_close or model else None,
                class_="column",
            ),
            element(
                "section", element("h2", "Settings"), _settings_form(frame, saved), class_="card"
            ),
            class_="profile",
        ),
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
    return element(
        "form",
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
        _select(
            "update",
            {n: _EVERY.get(n) or _every(n) for n in UPDATE_CHOICES},
            now.update_every_minutes,
        ),
        element("label", "Show mail and Slack messages of", for_="days"),
        _select("days", {n: _DAYS.get(n) or f"The last {n} days" for n in DAY_CHOICES}, now.days),
        element(
            "fieldset",
            element("legend", "Show these cards"),
            *(
                element(
                    "label",
                    element(
                        "input",
                        type="checkbox",
                        name=f"card_{card}",
                        value="on",
                        checked="" if card in now.cards else None,
                    ),
                    CARD_NAMES[card],
                    class_="check",
                )
                for card in Card
            ),
        ),
        element(
            "div",
            element("button", "Save", type="submit", class_="primary"),
            element("span", "Saved.", class_="note", role="status") if saved else None,
            class_="end",
        ),
        method="post",
        action="/profile",
        class_="settings",
    )


def _every(minutes: int) -> str:
    return f"Every {minutes} minutes" if minutes < 60 else f"Every {minutes // 60} hours"


def _select(name: str, choices: Mapping[int, str], chosen: int) -> Markup:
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
                    "This deletes the sign-in from this PC and takes its content off this page, with any reply"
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
