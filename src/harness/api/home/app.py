"""Decides what to answer to each request for the home page. Knows nothing about sockets."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from harness.agents.meetings import meeting_key
from harness.agents.reply import is_withheld
from harness.api.dashboard.app import FILES, Response
from harness.api.dashboard.server import LocalServer
from harness.api.home import (
    engine,
    memory,
    outside,
    pages,
    profile,
    search_page,
    talk_page,
    technical,
)
from harness.api.home.accounts import Account
from harness.api.home.agents import AgentPages
from harness.api.home.desk import Desk
from harness.api.home.protection import stopped_or_none
from harness.api.home.talker import Talker
from harness.clipboard import ClipboardError
from harness.connectors.outside_ai import OutsideAiError, find_provider
from harness.core.hardware import Pc
from harness.core.windows_start import StartupError
from harness.llm import LlmSettings
from harness.llm.choices import CHOICES
from harness.llm.setup import ModelSetup, Stage
from harness.memory import NoteError
from harness.memory.people import split_sender
from harness.schemas import (
    MAX_GOAL_CHARS,
    MAX_NOTE_CHARS,
    MAX_REPLY_CHARS,
    Card,
    Email,
    NewEvent,
    Verdict,
)
from harness.schemas.feedback import SUMMARY_VERDICTS
from harness.schemas.settings import MAX_PEOPLE, MAX_PERSON_CHARS

logger = logging.getLogger(__name__)

_CSS = Path(__file__).with_name("static") / "home.css"
_AGENTS_CSS = _CSS.with_name("agents.css")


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
        ai: ModelSetup | None = None,
        search_ai: ModelSetup | None = None,
        pc: Pc | None = None,
        save_model: Callable[[str], None] = lambda model: None,
        startup: profile.Startup | None = None,
        close: Callable[[], None] | None = None,
    ) -> None:
        """`copy` puts text on the clipboard of this PC. None if that does not work here. `test_notice` shows a
        pop-up and returns what to say about it, also None if there are none. `startup` is the
        choice to open with Windows, also None if there is none. `close` ends the app soon after the call.
        `llm` are the settings of the installation, for the technical options. `ai` gets the model of the agents, and
        `search_ai` the small one of the search."""
        self._desk = desk
        self._copy = copy
        self._made_up = made_up
        self._test_notice = test_notice
        self._llm = llm
        self._note = ""
        self._agents = AgentPages(desk.database, lambda: self._frame(pages.AGENTS_PATH))
        self._ai = ai
        self._search_ai = search_ai
        self._pc = pc or Pc()
        self._save_model = save_model
        self._startup = startup
        self._close = close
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
                | [
                    "profile",
                    "try-notice" | "delete-records" | "forget" | "startup" | "mode" | "options",
                ]
                | ["profile", "outside-ai"]
                | ["profile", "outside-ai", "off"]
                | ["profile", "memory", "save" | "delete" | "switch" | "forget"]
                | ["search"]
                | ["search", "on" | "off" | "download"]
                | ["talk"]
                | ["talk", "listen" | "done" | "stop" | "again" | "briefing" | "on" | "off"]
                | ["ai"]
                | ["quit"]
                | ["profile", _, "connect" | "cancel" | "disconnect"]
                | ["news", _, "again"]
                | [
                    "mail",
                    _,
                    "again"
                    | "reply"
                    | "copy"
                    | "check"
                    | "back"
                    | "send"
                    | "important"
                    | "read"
                    | "meeting"
                    | "mark"
                    | "rate"
                    | "note"
                    | "suggest",
                ]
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

    def _with_notice(self, current: str) -> pages.Frame:
        """For the pages that need the AI, or lead to it."""
        note = engine.engine_note(self._ai.look()) if self._ai else None
        return replace(self._frame(current), notice=note)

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
                return Response(200, pages.LISTS[name](self._with_notice(f"/{name}")))
            case [name] if name in pages.LISTS:
                text = f"{pages.CARD_NAMES[Card(name)]} is switched off. Switch it on in Profile."
                return Response(200, self.message("Switched off", text))
            case ["agents", *_] if desk.technical.on:
                return self._agents.get(_after_agents(target))
            case ["agents", *_]:
                text = "This page belongs to the technical mode. Switch that on in Profile."
                return Response(200, self.message("Switched off", text))
            case ["search"] if desk.finder:
                state = self._search_ai.look() if self._search_ai else None
                page = search_page.search_page(
                    self._with_notice(search_page.PATH), desk.finder, state
                )
                return Response(200, page)
            case ["talk"] if desk.talker:
                frame = self._with_notice(talk_page.PATH)
                return Response(200, talk_page.talk_page(frame, desk.talker))
            case ["profile"]:
                note, self._note = self._note, ""
                page = profile.profile_page(
                    self._frame("/profile"),
                    saved=parts.query == "saved",
                    note=note,
                    can_notify=self._test_notice is not None,
                    llm=self._llm_now(),
                    startup=self._startup,
                    can_close=self._close is not None,
                    model=self._ai.model if self._ai else None,
                    stopped=stopped_or_none(desk.database),
                )
                return Response(200, page)
            case ["ai"] if self._ai:
                page = engine.engine_page(
                    self._frame(None), self._ai.look(), self._ai.model, self._pc
                )
                return Response(200, page)
            case ["profile", "outside-ai"] if desk.outside:
                note, self._note = self._note, ""
                page = outside.outside_page(self._frame("/profile"), desk.outside, note)
                return Response(200, page)
            case ["profile", "memory"]:
                note, self._note = self._note, ""
                return Response(200, memory.memory_page(self._frame("/profile"), note))
            case ["profile", address] if account := self._account(address):
                return Response(200, profile.account_page(self._frame("/profile"), account))
            case ["mail", key] if email := desk.find_mail(key):
                behind = _behind(parts.query)
                first = not desk.was_opened(email)
                frame, below = self._frame(behind), None
                if behind == search_page.PATH and desk.finder:
                    below = search_page.search_content(frame, desk.finder, None)
                view = pages.OpenMail(
                    email,
                    None if is_withheld(email) else desk.summary(email),
                    desk.reply(email),
                    None if is_withheld(email) else desk.meetings(email),
                    can_copy=self._copy is not None,
                    slide_in=first,
                    below=below,
                )
                return Response(200, pages.mail_page(frame, view))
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
                known = back in desk.settings.cards or f"/{back}" in (
                    pages.AGENTS_PATH,
                    pages.SEARCH_PATH,
                    pages.TALK_PATH,
                )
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
            case ["profile", "forget"]:
                self._note = (
                    "The AI has forgotten your corrections."
                    if self._desk.forget_feedback()
                    else "Not everything could be deleted. Try again in a minute."
                )
                return Response(303, location="/profile")
            case ["profile", "memory", action]:
                return self._memory(action, form)
            case ["profile", "startup"] if self._startup:
                try:
                    self._startup.set("on" in form)
                except StartupError as error:
                    return Response(500, self.message("Not saved", f"{error}."))
                return Response(303, location="/profile")
            case ["profile", "outside-ai", *off] if desk.outside:
                provider = find_provider(form.get("provider", ""))
                try:
                    if off:
                        desk.outside.turn_off()
                        self._note = "Outside AI is off, and the key is deleted from this PC."
                    elif provider:
                        desk.outside.connect(provider, form.get("key", ""))
                        self._note = f"{provider.name} is connected."
                except OutsideAiError as error:
                    self._note = f"{error}."
                return Response(303, location=outside.PATH)
            case ["search", *action] if desk.finder:
                return self._search(action, form)
            case ["talk", *action] if desk.talker:
                return self._talk(desk.talker, action, form)
            case ["ai"] if self._ai:
                model = form.get("model")
                offered = {self._ai.model, *(choice.name for choice in CHOICES)}
                if model is not None and model not in offered:
                    return Response(400, self.message("Not known", "Choose one of the models."))
                if self._ai.begin(model) and model:
                    self._save_model(model)
                return Response(303, location="/ai")
            case ["quit"] if self._close:
                self._close()
                return Response(200, engine.closed_page())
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
            case ["mail", key, "read"] if email := desk.find_mail(key):
                desk.mark_read(email, form.get("read") == "yes")
                return Response(303, location=f"{_behind(parts.query)}#mail-{key}")
            case ["mail", key, action] if email := desk.find_mail(key):
                self._mail_action(email, action, form)
                back = pages.from_page(_behind(parts.query))
                return Response(303, location=f"/mail/{key}{back}")
        text = "This is no longer here. Go back to the start."
        return Response(404, self.message("Not found", text))

    def _memory(self, action: str, form: Mapping[str, str]) -> Response:
        desk = self._desk
        if action == "switch":
            desk.notes.switch("on" in form)
            self._note = f"Memory is {'on' if desk.notes.on else 'off'}."
        elif action == "forget":
            self._note = (
                "All notes are deleted."
                if desk.forget_notes()
                else "Not everything could be deleted. Try again in a minute."
            )
        else:
            typed = memory.read_note(form)
            if typed is None:
                text = "This note does not fit, so nothing was saved. Go back and try again."
                return Response(400, self.message("Not saved", text))
            text, kind, person, days, note_id = typed
            if action == "delete":
                desk.notes.delete(note_id)
                self._note = "The note is deleted."
            else:
                try:
                    desk.notes.save(text, kind, person, days=days, note_id=note_id)
                except NoteError as error:
                    text = f"{error}. Go back and try again."
                    return Response(400, self.message("Not saved", text))
                self._note = "Saved. The AI uses it from now on."
        desk.notes_changed()
        return Response(303, location=memory.PATH)

    def _search(self, action: Sequence[str], form: Mapping[str, str]) -> Response:
        """The question is in no address, because browsers save those."""
        finder, days = self._desk.finder, search_page.read_days(form.get("days", ""))
        if finder and not action:
            if question := " ".join(form.get("question", "").split())[:MAX_GOAL_CHARS]:
                finder.ask(question)
        elif finder and action == ["off"]:
            finder.turn_off()
        elif action == ["download"]:
            self._get_search_model()
        elif finder and days:
            self._get_search_model()
            finder.turn_on(days)
        else:
            return Response(400, self.message("Not saved", "Choose one of the times."))
        return Response(303, location=search_page.PATH)

    def _talk(self, talker: Talker, action: Sequence[str], form: Mapping[str, str]) -> Response:
        """As with the search, what the user asks is in no address."""
        match action:
            case []:
                if question := " ".join(form.get("question", "").split())[:MAX_GOAL_CHARS]:
                    talker.ask(question)
            case ["listen"]:
                talker.listen()
            case ["done"]:
                talker.finish()
            case ["stop"]:
                talker.stop()
            case ["again"]:
                talker.repeat()
            case ["briefing"]:
                talker.brief()
            case ["on"]:
                talker.turn_on()
            case ["off"]:
                talker.turn_off()
        return Response(303, location=talk_page.PATH)

    def _get_search_model(self) -> None:
        """Only if Ollama is there: the notice above the page leads to that."""
        if self._search_ai and self._search_ai.check().stage is Stage.NO_MODEL:
            self._search_ai.begin()

    def _llm_now(self) -> LlmSettings | None:
        """With the model that the user chose."""
        if self._llm is None or self._ai is None:
            return self._llm
        return self._llm.model_copy(update={"model": f"ollama_chat/{self._ai.model}"})

    def _account(self, address: str) -> Account | None:
        accounts = self._desk.accounts.values()
        return next((account for account in accounts if account.address == address), None)

    def _mail_action(self, email: Email, action: str, form: Mapping[str, str]) -> None:
        if is_withheld(email):  # no model may read it, and the page offers nothing for it
            return
        wish = " ".join(form.get("wish", "").split())[:MAX_GOAL_CHARS]
        # Browsers send line breaks as CR LF.
        text = form.get("text", "").replace("\r\n", "\n")[:MAX_REPLY_CHARS]
        note = form["note"].replace("\r\n", "\n")[: 2 * MAX_NOTE_CHARS] if "note" in form else None
        if action in ("important", "mark", "rate", "note", "suggest"):
            self._desk.typed(email, wish, text, note)  # they send along what is typed elsewhere
        elif note is not None:
            self._desk.typed(email, "", "", note)
        if action == "note":
            self._desk.save_note(email, note or "")
            return
        if action == "suggest":
            self._desk.suggest_note(email)
            return
        if action == "important":
            settings = self._desk.settings
            address = split_sender(email.sender)[1].casefold()
            people = settings.important_people
            if 0 < len(address) <= MAX_PERSON_CHARS and len(people) < MAX_PEOPLE:
                people = tuple(dict.fromkeys((*people, address)))
                self._desk.change_settings(settings.model_copy(update={"important_people": people}))
            return
        if action == "mark":
            self._desk.mark_important(email, form.get("important") == "yes")
            return
        if action == "rate":
            if (said := form.get("verdict", "")) in SUMMARY_VERDICTS:
                self._desk.rate_summary(email, Verdict(said))
            return
        if action == "again":
            self._desk.summary(email, again=True)
            return
        if action == "meeting":
            self._add_meeting(email, form)
            return
        if action == "reply":
            self._desk.write_reply(email, wish, text)
            return
        if action == "check":
            self._desk.typed(email, wish, text)
            self._desk.propose_reply(email, text)
            return
        if action == "back":
            self._desk.withdraw_reply(email)
            return
        if action == "send":
            self._desk.send_reply(email, form.get("proposal", ""))
            return
        reply = self._desk.reply(email)
        if self._desk.is_settled(email):
            return
        if self._copy is None or reply.slot.busy or not text.strip():
            return
        reply.text = text
        try:
            self._copy(text)
            reply.note = "Copied. Paste it into your reply in Gmail with Ctrl+V."
        except ClipboardError as error:
            reply.note = f"Not copied: {error}. Select the text and press Ctrl+C instead."
            return
        self._desk.reply_copied(email, text)

    def _add_meeting(self, email: Email, form: Mapping[str, str]) -> None:
        """Only a time that the page has offered for this email."""
        slot, key = self._desk.meetings(email), form.get("key", "")
        if slot and slot.value and key in {meeting_key(email, t) for t in slot.value.times}:
            self._desk.add_meeting(key, read_event(key, form), form)


def read_event(key: str, form: Mapping[str, str]) -> NewEvent | None:
    """What the user has checked, in the time of this PC. None if it is no meeting to come."""
    title = " ".join("".join(c if c.isprintable() else " " for c in form.get("title", "")).split())
    try:
        day = date.fromisoformat(form.get("day", ""))
        starts, ends = (
            datetime.combine(day, time.fromisoformat(form.get(name, ""))).astimezone()
            for name in ("starts", "ends")
        )
        if ends <= starts and starts.hour >= 12:  # after midnight, not mixed up
            ends = datetime.combine(day + timedelta(days=1), ends.time()).astimezone()
            if ends - starts > timedelta(hours=12):
                return None
        event = NewEvent(key=key, title=title, starts_at=starts, ends_at=ends)
    except (ValueError, OverflowError, OSError):  # pydantic's error is a ValueError too
        return None
    return event if event.starts_at > datetime.now().astimezone() else None


def _after_agents(target: str) -> str:
    return target.removeprefix(pages.AGENTS_PATH)


def _behind(query: str) -> str:
    """The page under the open email. Only these, so that no address can lead elsewhere."""
    named = f"/{dict(parse_qsl(query)).get('from', '')}"
    return named if named in ("/mails", pages.SEARCH_PATH) else "/"


def serve_home(home: Home, opened: Callable[[str], None]) -> None:
    """Run until Ctrl+C. `opened` gets the link once the server listens."""
    with LocalServer(home) as server:
        opened(server.url)
        server.serve_forever()
