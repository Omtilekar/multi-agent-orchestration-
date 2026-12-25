"""Decides what to answer to each request for the home page. Knows nothing about sockets."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from harness.agents.reply import is_withheld
from harness.api.dashboard.app import FILES, Response
from harness.api.dashboard.server import LocalServer
from harness.api.home import pages, profile, technical
from harness.api.home.accounts import Account
from harness.api.home.agents import AgentPages
from harness.api.home.desk import Desk
from harness.clipboard import ClipboardError
from harness.llm import LlmSettings
from harness.schemas import MAX_GOAL_CHARS, Card, Email
from harness.schemas.settings import MAX_PEOPLE, MAX_PERSON_CHARS

logger = logging.getLogger(__name__)

_CSS = Path(__file__).with_name("static") / "home.css"
_AGENTS_CSS = _CSS.with_name("agents.css")
MAX_REPLY_CHARS = 10_000


class Home:
    max_form_bytes = 64 * 1024

    def __init__(
        self,
        desk: Desk,
        *,
        copy: Callable[[str], None] | None = None,
        made_up: bool = False,
        test_notice: Callable[[], str] | None = None,
        llm: LlmSettings | None = None,
    ) -> None:
        """`llm` are the settings of the installation, for the technical options. `test_notice` shows a pop-up and returns what to say about it. None if that does not work here. `copy` puts text on the clipboard of this PC. None if that does not work here."""
        self._desk = desk
        self._copy = copy
        self._made_up = made_up
        self._test_notice = test_notice
        self._llm = llm
        self._note = ""
        self._agents = AgentPages(desk.database, lambda: self._frame(pages.AGENTS_PATH))
        fonts = {name: file for name, file in FILES.items() if name.endswith(".woff2")}
        self._files = {"home.css": ("text/css; charset=utf-8", _CSS.read_bytes()), **fonts}
        self._files["agents.css"] = ("text/css; charset=utf-8", _AGENTS_CSS.read_bytes())

    def get(self, target: str) -> Response:
        try:
            return self._get(target)
        except Exception as error:  # the message could quote an email
            return self._failed(error)

    def takes(self, target: str) -> bool:
        match urlsplit(target).path.split("/")[1:]:
            case (
                ["refresh"]
                | ["profile"]
                | ["profile", "try-notice" | "delete-records" | "mode" | "options"]
                | ["profile", _, "connect" | "cancel" | "disconnect"]
                | ["news", _, "again"]
                | ["mail", _, "again" | "reply" | "copy" | "important"]
            ):
                return True
            case ["agents", *_]:
                return self._desk.technical.on and self._agents.takes(_after_agents(target))
        return False

    def post(self, target: str, form: Mapping[str, str]) -> Response:
        """Always ends in another address, so that Reload does not send the form again."""
        try:
            return self._post(target, form)
        except Exception as error:
            return self._failed(error)

    def message(self, title: str, text: str) -> str:
        return self._frame(None).message(title, text)

    def _failed(self, error: Exception) -> Response:
        logger.error("home page failed: %s", type(error).__name__)
        text = "This page could not be made. Go back and try again."
        if self._desk.technical.on:
            text = f"This page could not be made: {type(error).__name__}."
        return Response(500, self.message("Something went wrong", text))

    def _frame(self, current: str | None) -> pages.Frame:
        now = datetime.now().astimezone()
        return pages.Frame(self._desk, now, current, made_up=self._made_up)

    def _get(self, target: str) -> Response:
        parts = urlsplit(target)
        path = parts.path.split("/")[1:]
        if len(path) == 1 and path[0] in self._files:
            content_type, content = self._files[path[0]]
            return Response(200, content, content_type)
        desk = self._desk
        match path:
            case [name] if name == "" or name in desk.settings.cards:
                desk.update_if_due()  # right away after the PC was asleep
                return Response(200, pages.LISTS[name](self._frame(f"/{name}")))
            case [name] if name in pages.LISTS:
                text = f"{pages.CARD_NAMES[Card(name)]} is switched off. Switch it on in Profile."
                return Response(200, self.message("Switched off", text))
            case ["agents", *_] if desk.technical.on:
                return self._agents.get(_after_agents(target))
            case ["agents", *_]:
                text = "This page belongs to the technical mode. Switch that on in Profile."
                return Response(200, self.message("Switched off", text))
            case ["profile"]:
                note, self._note = self._note, ""
                page = profile.profile_page(
                    self._frame("/profile"),
                    saved=parts.query == "saved",
                    note=note,
                    can_notify=self._test_notice is not None,
                    llm=self._llm,
                )
                return Response(200, page)
            case ["profile", address] if account := self._account(address):
                return Response(200, profile.account_page(self._frame("/profile"), account))
            case ["mail", key] if email := desk.find_mail(key):
                behind = _behind(parts.query)
                first = not desk.was_opened(email)
                view = pages.OpenMail(
                    email,
                    None if is_withheld(email) else desk.summary(email),
                    desk.reply(email),
                    can_copy=self._copy is not None,
                    slide_in=first,
                )
                return Response(200, pages.mail_page(self._frame(behind), view))
            case ["news", key] if headline := desk.find_headline(key):
                desk.article(headline)
                return Response(200, pages.news_page(self._frame("/news"), headline))
        text = "This is no longer here, or never was. Go back to the start."
        return Response(404, self.message("Not found", text))

    def _post(self, target: str, form: Mapping[str, str]) -> Response:
        parts = urlsplit(target)
        desk = self._desk
        match parts.path.split("/")[1:]:
            case ["refresh"]:
                card = form.get("card", "")
                desk.refresh(Card(card) if card in desk.settings.cards else None)
                back = form.get("back", "").removeprefix("/")
                known = back in desk.settings.cards or f"/{back}" == pages.AGENTS_PATH
                return Response(303, location=f"/{back}" if known else "/")
            case ["profile"]:
                settings = profile.read_settings(form, desk.settings)
                if settings is None:
                    text = "These settings do not fit, so nothing was saved. Go back and try again."
                    return Response(400, self.message("Not saved", text))
                desk.change_settings(settings)
                return Response(303, location="/profile?saved#settings")
            case ["agents", *_] if desk.technical.on:
                return self._agents.post(_after_agents(target), form)
            case ["profile", "mode"]:
                on = "on" in form
                desk.change_technical(desk.technical.model_copy(update={"on": on}))
                self._note = f"You are now in the {'technical' if on else 'simple'} mode."
                return Response(303, location="/profile")
            case ["profile", "options"] if self._llm and desk.technical.on:
                options = technical.read_options(form, self._llm)
                if options is None:
                    text = "These options do not fit, so nothing was saved. Go back and try again."
                    return Response(400, self.message("Not saved", text))
                desk.change_technical(options)
                self._note = "The AI options are saved. They count for new work. An open reply draft keeps the old ones."
                return Response(303, location="/profile")
            case ["profile", "try-notice"]:
                self._note = self._test_notice() if self._test_notice else ""
                return Response(303, location="/profile")
            case ["profile", "delete-records"]:
                self._note = desk.delete_records()
                return Response(303, location="/profile")
            case ["profile", address, action] if account := self._account(address):
                if action == "connect":
                    desk.connect(account.card, form)
                elif action == "cancel":
                    desk.cancel_connect(account.card)
                else:
                    desk.disconnect(account.card)
                return Response(303, location=f"/profile/{address}")
            case ["news", key, "again"] if headline := desk.find_headline(key):
                desk.article(headline, again=True)
                return Response(303, location=f"/news/{key}")
            case ["mail", key, action] if email := desk.find_mail(key):
                self._mail_action(email, action, form)
                back = "?from=mails" if _behind(parts.query) == "/mails" else ""
                return Response(303, location=f"/mail/{key}{back}")
        text = "This is no longer here. Go back to the start."
        return Response(404, self.message("Not found", text))

    def _account(self, address: str) -> Account | None:
        accounts = self._desk.accounts.values()
        return next((account for account in accounts if account.address == address), None)

    def _mail_action(self, email: Email, action: str, form: Mapping[str, str]) -> None:
        if is_withheld(email):  # no model may read it, and the page offers nothing for it
            return
        if action == "important":
            settings = self._desk.settings
            address = pages.split_sender(email.sender)[1].casefold()
            people = settings.important_people
            if 0 < len(address) <= MAX_PERSON_CHARS and len(people) < MAX_PEOPLE:
                people = tuple(dict.fromkeys((*people, address)))
                self._desk.change_settings(settings.model_copy(update={"important_people": people}))
            return
        if action == "again":
            self._desk.summary(email, again=True)
            return
        wish = " ".join(form.get("wish", "").split())[:MAX_GOAL_CHARS]
        # Browsers send line breaks as CR LF.
        text = form.get("text", "").replace("\r\n", "\n")[:MAX_REPLY_CHARS]
        if action == "reply":
            self._desk.write_reply(email, wish, text)
            return
        reply = self._desk.reply(email)
        if self._copy is None or reply.slot.busy or not text.strip():
            return
        reply.text = text
        try:
            self._copy(text)
            reply.note = "Copied. Paste it into your reply in Gmail with Ctrl+V."
        except ClipboardError as error:
            reply.note = f"Not copied: {error}. Select the text and press Ctrl+C instead."


def _after_agents(target: str) -> str:
    return target.removeprefix(pages.AGENTS_PATH)


def _behind(query: str) -> str:
    """The page under the open email. Only these two, so that no address can lead elsewhere."""
    return "/mails" if dict(parse_qsl(query)).get("from") == "mails" else "/"


def serve_home(home: Home, opened: Callable[[str], None]) -> None:
    """Run until Ctrl+C. `opened` gets the link once the server listens."""
    with LocalServer(home) as server:
        opened(server.url)
        server.serve_forever()
