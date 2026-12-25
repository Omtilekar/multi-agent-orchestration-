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
from harness.api.home import pages
from harness.api.home.desk import Desk
from harness.clipboard import ClipboardError
from harness.schemas import MAX_GOAL_CHARS, Email

logger = logging.getLogger(__name__)

_CSS = Path(__file__).with_name("static") / "home.css"
MAX_REPLY_CHARS = 10_000


class Home:
    max_form_bytes = 64 * 1024

    def __init__(
        self,
        desk: Desk,
        *,
        copy: Callable[[str], None] | None = None,
        made_up: bool = False,
    ) -> None:
        """`copy` puts text on the clipboard of this PC. None if that does not work here."""
        self._desk = desk
        self._copy = copy
        self._made_up = made_up
        fonts = {name: file for name, file in FILES.items() if name.endswith(".woff2")}
        self._files = {"home.css": ("text/css; charset=utf-8", _CSS.read_bytes()), **fonts}

    def get(self, target: str) -> Response:
        try:
            return self._get(target)
        except Exception as error:  # the message could quote an email
            return self._failed(error)

    def takes(self, target: str) -> bool:
        match urlsplit(target).path.split("/")[1:]:
            case ["refresh"] | ["news", _, "again"] | ["mail", _, "again" | "reply" | "copy"]:
                return True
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
            case [("" | "mails" | "news" | "github" | "slack") as name]:
                desk.refresh(only_if_old=True)
                return Response(200, pages.LISTS[name](self._frame(f"/{name}")))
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
                desk.refresh()
                return Response(303, location="/")
            case ["news", key, "again"] if headline := desk.find_headline(key):
                desk.article(headline, again=True)
                return Response(303, location=f"/news/{key}")
            case ["mail", key, action] if email := desk.find_mail(key):
                self._mail_action(email, action, form)
                back = "?from=mails" if _behind(parts.query) == "/mails" else ""
                return Response(303, location=f"/mail/{key}{back}")
        text = "This is no longer here. Go back to the start."
        return Response(404, self.message("Not found", text))

    def _mail_action(self, email: Email, action: str, form: Mapping[str, str]) -> None:
        if is_withheld(email):  # no model may read it, and the page offers nothing for it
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


def _behind(query: str) -> str:
    """The page under the open email. Only these two, so that no address can lead elsewhere."""
    return "/mails" if dict(parse_qsl(query)).get("from") == "mails" else "/"


def serve_home(home: Home, opened: Callable[[str], None]) -> None:
    """Run until Ctrl+C. `opened` gets the link once the server listens."""
    with LocalServer(home) as server:
        opened(server.url)
        server.serve_forever()
