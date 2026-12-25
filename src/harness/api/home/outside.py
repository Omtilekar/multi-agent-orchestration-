"""The page to connect the AI of another company for the news, and the card on the Profile page that leads to it."""

from __future__ import annotations

from harness.agents.outside import OutsideNews
from harness.api.dashboard.html import Child, Markup, element
from harness.api.home.pages import Frame, outside, title
from harness.api.home.parts import moment
from harness.connectors.outside_ai import PROVIDERS, Provider
from harness.schemas import OutsideSend, SendStatus

PATH = "/profile/outside-ai"

_ENDED = {
    SendStatus.STARTED: "may have been sent",
    SendStatus.ANSWERED: "answered",
    SendStatus.FAILED: "no usable answer",
}


def outside_card(news: OutsideNews) -> Markup:
    now = news.connected()
    text = "Off. The AI on this PC does everything."
    if now:
        text = f"On: {now[0].name} sums up the news."
    elif not news.readable():
        text = "The key on this PC could not be read, so nothing is sent."
    return element(
        "section",
        element("h2", "Outside AI"),
        element("p", text),
        element(
            "p",
            "Optional, for AI news only. Mail, messages and everything else about you is never sent.",
            class_="quiet",
        ),
        element("a", "Manage" if now else "Connect", href=PATH, class_="button"),
        class_="card this-app",
    )


def outside_page(frame: Frame, news: OutsideNews, note: str = "") -> str:
    now, content = news.connected(), list[Child]()
    if note:
        content.append(element("p", note, class_="note", role="status"))
    if now:
        provider, connected = now
        content += [
            element("p", f"{provider.name} sums up the news articles that you open."),
            element("p", f"Model: {connected.model}. {provider.data}", class_="quiet"),
            _turn_off(),
            element(
                "p",
                f"To end the key for good, also delete it at {provider.name}.",
                class_="quiet",
            ),
        ]
    elif not news.readable():
        content += [
            element(
                "p",
                "The key on this PC could not be read, so nothing is sent. Try again later, or delete it.",
            ),
            _turn_off(),
        ]
    else:
        content += [
            element(
                "p",
                "Another company's AI can sum up the news articles that you open. It gets the public article and"
                " nothing else. You pay that company for each summary.",
            ),
            _connect_form(),
        ]
    return frame.page(
        "Outside AI",
        element("a", "Back to Profile", href="/profile", class_="back"),
        title("Outside AI"),
        element("section", *content, class_="card account"),
        _record(frame, news.record()),
    )


def _turn_off() -> Markup:
    return element(
        "form",
        element("button", "Turn off and delete the key", type="submit"),
        method="post",
        action=f"{PATH}/off",
    )


def _connect_form() -> Markup:
    return element(
        "form",
        element(
            "fieldset",
            element("legend", "Which one?"),
            *(_choice(provider) for provider in PROVIDERS),
        ),
        element("label", "API key", for_="key"),
        element(
            "input",
            id="key",
            name="key",
            required="",
            # Not a password field: browsers offer to save those, and may copy them to a cloud account.
            class_="secret",
            autocomplete="off",
            spellcheck="false",
        ),
        element("p", "It is kept in Windows Credential Manager on this PC.", class_="quiet"),
        element("div", element("button", "Connect", type="submit", class_="primary"), class_="end"),
        method="post",
        action=PATH,
        class_="settings",
    )


def _choice(provider: Provider) -> Markup:
    article = "an" if provider.name[0] in "AEIO" else "a"
    return element(
        "div",
        element(
            "label",
            element(
                "input",
                type="radio",
                name="provider",
                value=provider.id,
                required="",
            ),
            element("span", element("b", provider.name), element("small", provider.data)),
            class_="choice",
        ),
        outside(provider.key_page, f"Get {article} {provider.name} key", class_="get"),
        class_="provider",
    )


def _record(frame: Frame, sends: list[OutsideSend]) -> Markup:
    rows = [
        element(
            "div",
            element(
                "span",
                element("b", send.title),
                element("small", f"{send.ai}, {send.characters} characters, {_ENDED[send.status]}"),
            ),
            element("small", moment(send.sent_at.astimezone(), frame.now)),
            class_="row",
        )
        for send in sends
    ]
    return element(
        "section",
        element("h2", "What was sent"),
        *(rows or [element("p", "Nothing so far.", class_="quiet")]),
        class_="card account sent",
    )
