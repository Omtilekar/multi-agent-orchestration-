"""The `harness` command: ask one question, get one answer from the agents that the planner picks."""

from __future__ import annotations

import _thread
import argparse
import asyncio
import getpass
import logging
import sqlite3
import sys
import textwrap
import time
import webbrowser
from collections.abc import Awaitable, Callable, Iterator, Sequence
from concurrent.futures import wait
from contextlib import contextmanager, suppress
from datetime import date, datetime, timedelta
from functools import partial
from pathlib import Path
from threading import Event, Timer
from urllib.parse import urljoin
from uuid import uuid4

from anyio.from_thread import BlockingPortal, start_blocking_portal

from harness.agents.aloud import answer_aloud, say_briefing, wants_briefing
from harness.agents.chat import ChatOutputError, chat_part, email_part, news_part, slack_part
from harness.agents.dispatch import Answer, carry_out
from harness.agents.flow import write_briefing
from harness.agents.markdown import notes, to_markdown
from harness.agents.news import NewsOutputError, summarize_article
from harness.agents.outside import OutsideNews, pretend_to_ask, pretend_to_connect
from harness.agents.planner import make_plan
from harness.agents.reply import (
    RECENT_DAYS,
    WANTS_REPLY,
    WITHHELD_NOTE,
    ReplyOutputError,
    ReplyWriter,
    draft_notes,
    emails_to_answer,
    is_withheld,
)
from harness.agents.run import AgentOutputError, Run
from harness.agents.search import NOTHING_FITS, SearchOutputError, answer_from_search
from harness.agents.slack import SlackOutputError
from harness.agents.summary import SummaryOutputError
from harness.api.dashboard import serve
from harness.api.github_page import error_page, to_page, to_text
from harness.api.home import Desk, Home, serve_home
from harness.api.home.accounts import fake_accounts, real_accounts
from harness.api.home.desk import Sources
from harness.api.home.notices import Notices
from harness.api.home.profile import Startup
from harness.api.home.technical import with_options
from harness.clipboard import ClipboardError, can_copy, copy
from harness.connectors.calendar import (
    CalendarError,
    FakeCalendar,
    GoogleCalendar,
    calendar_store,
    calendar_token,
)
from harness.connectors.calendar import log_in as log_in_to_calendar
from harness.connectors.calendar import log_out as log_out_of_calendar
from harness.connectors.github import (
    NEW_TOKEN_URL,
    FakeGitHub,
    GitHubError,
    RealGitHub,
    WindowsTokenStore,
)
from harness.connectors.github import log_in as log_in_to_github
from harness.connectors.gmail import (
    AccessToken,
    FakeInbox,
    GmailInbox,
    InboxError,
    WindowsSignInStore,
    log_in,
    log_out,
    secrets_dir,
)
from harness.connectors.gmail.credentials import SignInStore
from harness.connectors.gmail.google import (
    GmailAnswerUnreadableError,
    GmailBusyError,
    GmailRefusedError,
    GmailSignInNeededError,
    GmailUnreachableError,
)
from harness.connectors.gmail.tools import MAX_DAYS, describe_time
from harness.connectors.news import NewsClient, NewsError, open_news
from harness.connectors.outbox import (
    FakeOutbox,
    GmailOutbox,
    OutboxError,
    sending_store,
    sending_token,
)
from harness.connectors.outbox import log_out as log_out_of_sending
from harness.connectors.outside_ai import MemoryKeyStore, WindowsKeyStore
from harness.connectors.slack import (
    FakeWorkspace,
    SlackError,
    SlackWorkspace,
    WindowsSlackStore,
    Workspace,
    client_id,
)
from harness.connectors.slack import log_in as log_in_to_slack
from harness.connectors.slack import log_out as log_out_of_slack
from harness.connectors.slack.api import (
    SlackAnswerUnreadableError,
    SlackBusyError,
    SlackRefusedError,
    SlackSignInNeededError,
    SlackUnreachableError,
)
from harness.core.daily import DailyError, next_start, start_daily, stop_daily
from harness.core.errors import ToolError
from harness.core.github_update import collect_updates
from harness.core.hardware import look_at_pc
from harness.core.retention import delete_old_records, retention_days
from harness.core.task_board import TaskBoard
from harness.core.windows_start import (
    can_start_with_windows,
    set_start_with_windows,
    starts_with_windows,
)
from harness.env import load_env
from harness.llm import LlmSettings, LocalEmbedder, ModelCallError, RunLimitError
from harness.llm.setup import ModelSetup
from harness.memory import ChatMemory, NoteBook, NoteError, wants_to_remember
from harness.memory.library import MailShelf, NoteShelf, Shelf, SlackShelf
from harness.memory.notes import for_chat
from harness.memory.people import split_sender
from harness.memory.search import DAY_CHOICES, SearchIndex
from harness.notifications import NotificationError, can_notify, notify
from harness.schemas import (
    MAX_GOAL_CHARS,
    Briefing,
    Card,
    ChatAnswer,
    ChatContext,
    ChatTurn,
    Email,
    EmailCategory,
    EmailResult,
    Headline,
    HeadlineList,
    HomeSettings,
    NewsAnswer,
    NewsSummary,
    NoteKind,
    Plan,
    PlanStep,
    ReplyDraft,
    SlackResult,
    Specialist,
)
from harness.schemas.search import FoundPassage, FoundPassages, SearchAnswer, SearchSource
from harness.storage import (
    AuditRepository,
    BriefingRepository,
    ChatRepository,
    Database,
    FeedbackRepository,
    OutsideRepository,
    SearchRepository,
    SettingsRepository,
    TaskRepository,
    database_path,
)
from harness.storage.database import PROJECT_ROOT
from harness.voice import (
    LocalSpeech,
    VoiceError,
    VoiceKit,
    VoiceModels,
    hear_question,
    read_aloud,
    voice_folder,
)
from harness.voice.sound import has_sound, microphone, play

# A tool failure passes on only the name of the error.
_GMAIL_HELP = {
    type(error).__name__: str(error)
    for error in (
        GmailBusyError(),
        GmailRefusedError("reason not known"),
        GmailSignInNeededError(),
        GmailUnreachableError(),
    )
}
_GMAIL_HELP[GmailAnswerUnreadableError.__name__] = (
    f"{GmailAnswerUnreadableError()}. Run: uv run harness --check"
)
_SLACK_HELP = {
    type(error).__name__: str(error)
    for error in (
        SlackAnswerUnreadableError(),
        SlackBusyError(),
        SlackRefusedError("run harness --check slack for the reason"),
        SlackSignInNeededError(),
        SlackUnreachableError(),
    )
}
FAKE_INBOX = PROJECT_ROOT / "tests" / "fixtures" / "emails" / "inbox.json"
FAKE_NEWS = PROJECT_ROOT / "tests" / "fixtures" / "news"
FAKE_SLACK = PROJECT_ROOT / "tests" / "fixtures" / "slack" / "workspace.json"
FAKE_CALENDAR = PROJECT_ROOT / "tests" / "fixtures" / "calendar" / "events.json"
FAKE_GITHUB = PROJECT_ROOT / "tests" / "fixtures" / "github" / "update.json"

DEFAULT_QUESTION = "What needs my attention?"
CHOSEN_MODEL = "model"
"""The name of the setting. Only the home page uses it: the commands take HARNESS_MODEL."""
MAX_BRIEFING_DAYS = 7
NO_AGENT = "None of the agents can answer that. They can look in your email inbox, in Slack, and at this week's AI news."
_NAMES = {
    Specialist.EMAIL: "Your email",
    Specialist.SLACK: "Slack",
    Specialist.NEWS: "AI news",
    Specialist.CHAT: "Chat",
}
CHAT_COMMANDS = (
    "/reply drafts an answer to an email, /remember saves a note for later, /quit stops the chat, and /forget"
    " deletes all saved chats."
)
MAX_REPLY_CHOICES = 15
MAX_EXCERPT_CHARS = 200
_SOURCES = {SearchSource.MAIL: "mail", SearchSource.SLACK: "Slack", SearchSource.NOTE: "note"}
_NOT_READ = "{} more emails were not looked at. A name or topic finds older ones."
MAX_SHOWN_CHARS = 1500
"""Of the email that is answered. The user can read the rest in Gmail."""


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="harness",
        description="Ask about your Gmail inbox, Slack and this week's AI news. The agents can only read.",
    )
    parser.add_argument("question", nargs="?", help=f"default: {DEFAULT_QUESTION}")
    parser.add_argument(
        "--fake", action="store_true", help="use made-up mail, messages, news and runs"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--briefing",
        action="store_true",
        help="write the daily briefing: your email since the last one, at least since yesterday",
    )
    mode.add_argument(
        "--chat", action="store_true", help="ask several questions; remembers earlier chats"
    )
    mode.add_argument(
        "--reply",
        action="store_true",
        help="draft an answer to an email, for you to copy; the question is then a name or topic to find it",
    )
    mode.add_argument(
        "--search",
        action="store_true",
        help="find an answer in your mail, Slack and notes by meaning; switch it on in Search on the home page first",
    )
    mode.add_argument(
        "--voice",
        action="store_true",
        help="ask with your voice and hear the answer, on this PC only",
    )
    mode.add_argument("--news", action="store_true", help="show AI news headlines and summaries")
    mode.add_argument(
        "--dashboard", action="store_true", help="show past runs in the browser, on this PC only"
    )
    mode.add_argument(
        "--home",
        action="store_true",
        help="your day in the browser: mail with summaries and reply drafts, AI news, GitHub, Slack and your calendar",
    )
    for flag, about in (
        ("--login", "sign in to Gmail, Slack or Google Calendar"),
        ("--logout", "forget the sign-in"),
        ("--check", "test the connection; shows no email or message text"),
    ):
        mode.add_argument(
            flag,
            nargs="?",
            const="gmail",
            choices=["gmail", "slack", "calendar"],
            help=f"{about} (gmail)",
        )
    mode.add_argument(
        "--github", action="store_true", help="show what is new on GitHub and what waits for you"
    )
    mode.add_argument(
        "--github-page", action="store_true", help="the same, as a page in the browser"
    )
    mode.add_argument(
        "--github-daily",
        metavar="TIME",
        help="open that page every day at this time, such as 07:00; 'off' stops it",
    )
    mode.add_argument("--github-login", action="store_true", help="connect GitHub, read-only")
    mode.add_argument("--github-logout", action="store_true", help="forget the GitHub token")
    args = parser.parse_args(argv)
    if args.fake and (args.login or args.logout or args.check):
        parser.error("--fake does not go with --login, --logout or --check")
    if (
        args.github
        or args.github_page
        or args.github_daily is not None
        or args.github_login
        or args.github_logout
    ):
        if args.question is not None:
            parser.error("the --github options take no question")
        if args.github or args.github_page:
            return _github(fake=args.fake, page=args.github_page)
        if args.fake:
            parser.error("--fake goes only with --github and --github-page")
        if args.github_daily is not None:
            return _github_daily(args.github_daily)
        return _github_sign_in() if args.github_login else _github_sign_out()
    if args.dashboard:
        if args.question is not None:
            parser.error("--dashboard takes no question")
        return _dashboard(fake=args.fake)
    if args.home:
        if args.question is not None:
            parser.error("--home takes no question")
        with _quiet_adk():
            return _home(fake=args.fake)
    if args.news:
        if args.question is not None:
            parser.error("--news takes no question")
        with _quiet_adk():
            return _news(FAKE_NEWS if args.fake else None)
    if "calendar" in (args.login, args.logout, args.check):
        if args.check:
            return _check_calendar()
        return _sign_in_to_calendar() if args.login else _sign_out_of_calendar()
    if args.check:
        return _check_slack() if args.check == "slack" else _check_gmail()
    if args.login or args.logout:
        if "slack" in (args.login, args.logout):
            return _sign_in_to_slack() if args.login else _sign_out_of_slack()
        return _sign_in() if args.login else _sign_out()
    if args.chat:
        if args.question is not None:
            parser.error("--chat takes no question")
        with _quiet_adk():
            return _chat(fake=args.fake)
    if args.voice:
        if args.question is not None:
            parser.error("--voice takes no question")
        with _quiet_adk():
            return _voice(fake=args.fake)
    if args.reply:
        with _quiet_adk():
            return _reply_once((args.question or "").strip(), fake=args.fake)
    if args.briefing:
        if args.question is not None:
            parser.error("--briefing takes no question")
        with _quiet_adk():
            return _run(None, fake=args.fake)
    if args.search and not (args.question or "").strip():
        parser.error("--search needs a question")
    question: str = (DEFAULT_QUESTION if args.question is None else args.question).strip()
    if not 0 < len(question) <= MAX_GOAL_CHARS:
        parser.error(f"the question must have 1 to {MAX_GOAL_CHARS} characters")

    with _quiet_adk():
        if args.search:
            return _search(question, fake=args.fake)
        return _run(question, fake=args.fake)


@contextmanager
def _quiet_adk() -> Iterator[None]:
    """ADK prints a traceback for every failure. The short messages below are enough here."""
    adk = logging.getLogger("google_adk")
    propagate, silence = adk.propagate, logging.NullHandler()
    adk.propagate = False
    adk.addHandler(silence)
    try:
        yield
    finally:
        adk.propagate = propagate
        adk.removeHandler(silence)


def forget_sign_ins() -> bool:
    """Before the app is uninstalled. One that fails does not stop the others. Returns False if the user has to
    end an access at Google, Slack, GitHub or the company of an outside AI by hand."""

    def forget_github() -> bool:
        store = WindowsTokenStore()
        had_token = store.load() is not None
        store.delete()
        return not had_token  # GitHub has no way to end this kind of token from here

    def forget_outside_ai() -> bool:
        keys = WindowsKeyStore()
        had_key = keys.load() is not None
        keys.delete()
        return not had_key  # only the user can end a key, at the company that made it

    def forget_daily() -> bool:
        stop_daily()
        return True

    def with_gmail(store: SignInStore, log_out: Callable[..., bool]) -> bool:
        """Google is told with Gmail, if both use the same app."""
        gmail = WindowsSignInStore()
        own, mail = store.load(), gmail.load()
        shared = own and mail and own.client_id == mail.client_id
        return log_out(store, [gmail]) or bool(shared)

    steps: tuple[Callable[[], bool], ...] = (
        # Both before Gmail.
        lambda: with_gmail(sending_store(), log_out_of_sending),
        lambda: with_gmail(calendar_store(), log_out_of_calendar),
        lambda: log_out(WindowsSignInStore()),
        lambda: log_out_of_slack(WindowsSlackStore()),
        forget_github,
        forget_outside_ai,
        forget_daily,
    )
    all_ended = True
    for sign_out in steps:
        try:
            ended = sign_out()
        except Exception as error:  # whatever it is, the others must still be deleted
            print(f"Not signed out: {type(error).__name__}", file=sys.stderr)
            ended = False
        all_ended = all_ended and ended
    return all_ended


def _sign_in() -> int:
    try:
        load_env()
        address = log_in(secrets_dir(), WindowsSignInStore(), _open_browser)
    except ValueError as error:  # from load_env, which never quotes a value
        return _fail(f"Settings problem: {error}")
    except InboxError as error:
        return _fail(f"{error}.")
    except KeyboardInterrupt:
        return _fail("Stopped.")
    _print(f"Signed in as {address}. The harness can read this mailbox, and nothing else.")
    return 0


def _open_browser(url: str, name: str = "Google") -> None:
    print(f"Sign in with {name} in your browser. If it does not open, go to:\n{url}\n", flush=True)
    webbrowser.open(url)


def _sign_in_to_slack() -> int:
    try:
        load_env()
        browser = partial(_open_browser, name="Slack")
        workspace = log_in_to_slack(client_id(), WindowsSlackStore(), browser)
    except ValueError as error:  # from load_env, which never quotes a value
        return _fail(f"Settings problem: {error}")
    except SlackError as error:
        return _fail(f"{error}.")
    except KeyboardInterrupt:
        return _fail("Stopped.")
    _print(f"Signed in to {workspace}. The harness can read your messages there, and nothing else.")
    return 0


def _sign_out_of_slack() -> int:
    try:
        told_slack = log_out_of_slack(WindowsSlackStore())
    except SlackError as error:
        return _fail(f"{error}.")
    print("Signed out. The Slack sign-in is deleted from this computer.")
    if not _forget_search(SearchSource.SLACK):
        print(
            "What was saved for the search could not be deleted. Switch search off on the home page."
        )
    if not told_slack:
        print("Slack could not be told. Remove the app in Slack under Settings, Manage apps.")
    return 0


def _check_slack() -> int:
    """Prints only counts and error codes, so the user can share the output."""
    try:
        sign_in = WindowsSlackStore().load()
        if sign_in is None:
            raise SlackSignInNeededError
        week_ago = datetime.now().astimezone() - timedelta(days=7)
        found = SlackWorkspace(sign_in.token).read(week_ago)
    except SlackError as error:
        return _fail(f"{error}.")
    except KeyboardInterrupt:
        return _fail("Stopped.")
    except Exception as error:  # the message could quote a Slack message
        return _fail(f"The check failed: {type(error).__name__}")
    messages = sum(len(conversation.messages) for conversation in found.conversations)
    print(f"Last 7 days: {messages} messages in {len(found.conversations)} conversations")
    if found.not_read:
        print(f"Not read, or only in part: {found.not_read} conversations")
    print("Slack works.")
    return 0


def _sign_in_to_calendar() -> int:
    try:
        load_env()
        others = [WindowsSignInStore(), sending_store()]
        log_in_to_calendar(secrets_dir(), calendar_store(), others, _open_browser)
    except ValueError as error:  # from load_env, which never quotes a value
        return _fail(f"Settings problem: {error}")
    except CalendarError as error:
        return _fail(f"{error}.")
    except KeyboardInterrupt:
        return _fail("Stopped.")
    print(
        "Signed in to Google Calendar. The harness reads your events, and adds one only when you click Add."
    )
    return _check_calendar()  # shows right away whether the Calendar API is switched on


def _sign_out_of_calendar() -> int:
    try:
        told_google = log_out_of_calendar(calendar_store(), [WindowsSignInStore(), sending_store()])
    except CalendarError as error:
        return _fail(f"{error}.")
    print("Signed out. The Google Calendar sign-in is deleted from this computer.")
    if not told_google:
        print(
            "Google was not told, because that could end reading and sending mail too. To end all of it at Google, go to"
            " https://myaccount.google.com/connections"
        )
    return 0


def _check_calendar() -> int:
    """Prints only a count, so the user can share the output."""
    now = datetime.now().astimezone()
    try:
        found = GoogleCalendar(calendar_store()).read(now, now + timedelta(days=7))
    except CalendarError as error:
        return _fail(f"{error}.")
    except KeyboardInterrupt:
        return _fail("Stopped.")
    except Exception as error:  # the message could quote an event
        return _fail(f"The check failed: {type(error).__name__}")
    print(f"Next 7 days: {len(found.events)} events\nGoogle Calendar works.")
    return 0


def _sign_out() -> int:
    try:
        shared = any(store.load() for store in (calendar_store(), sending_store()))
        told_google = log_out(WindowsSignInStore(), shared=shared)
    except InboxError as error:
        return _fail(f"{error}.")
    print("Signed out. The Gmail sign-in is deleted from this computer.")
    if not _forget_feedback():
        print("Your corrections could not be deleted. Close the home page and sign out again.")
    if not told_google:
        print(
            "Google was not told, or could not be reached. To end the access there, for Google Calendar and sending replies too, go to"
            " https://myaccount.google.com/connections"
        )
    return 0


def _forget_search(source: SearchSource) -> bool:
    try:
        load_env()
        path = database_path()
        if path.exists():
            SearchRepository(Database(path)).delete_source(source)
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        return False
    return True


def _forget_feedback() -> bool:
    """What was learned from the mail of this account, and what the search knows of it."""
    try:
        load_env()
        path = database_path()
        if path.exists():
            database = Database(path)
            FeedbackRepository(database).delete_all()
            SearchRepository(database).delete_source(SearchSource.MAIL)
            database.compact()
    except (OSError, ValueError, RuntimeError, sqlite3.Error):
        return False
    return True


def _check_gmail() -> int:
    """Prints only counts and error codes, so the user can share the output."""
    inbox = GmailInbox(AccessToken(WindowsSignInStore()))
    week_ago = datetime.now().astimezone() - timedelta(days=7)
    try:
        found = inbox.search([], week_ago, False)
        no_text = sum(not email.body for email in found.emails)
        print(
            f"Last 7 days: {len(found.emails)} emails read ({no_text} without text),"
            f" {len(found.not_loaded)} not read"
        )
        for problem, count in inbox.problems.items():
            print(f"Unreadable: {count} x {problem}")
        none = inbox.search([uuid4().hex], week_ago, False)
        print(f"Search without matches: {len(none.emails)} emails")
    except InboxError as error:
        return _fail(f"{error}.")
    except KeyboardInterrupt:
        return _fail("Stopped.")
    except Exception as error:  # the message could quote an email
        return _fail(f"The check failed: {type(error).__name__}")
    print("Gmail works.")
    return 0


def _prepare(*, fake: bool) -> tuple[LlmSettings, Database] | None:
    """Settings and database, with old records deleted. None if the user was told what is wrong."""
    try:
        load_env()
        settings = LlmSettings.from_env()
        keep_days = retention_days()
    except ValueError as error:  # these messages never quote a value
        _fail(f"Settings problem: {error}")
        return None
    database = _open_database(keep_days, fake=fake)
    return (settings, database) if database else None


def _open_database(keep_days: int, *, fake: bool) -> Database | None:
    path = database_path(made_up=fake)
    try:
        database = Database(path)
        delete_old_records(database, keep_days)
        _delete_old_github_page(keep_days, fake=fake)
    except (OSError, sqlite3.Error) as error:
        _fail(f"Cannot use the database {path}: {type(error).__name__}")
        return None
    return database


def _new_run(settings: LlmSettings, database: Database, token: AccessToken | None) -> Run:
    """`token` is None for the made-up inbox."""
    now = datetime.now().astimezone()
    return Run(
        run_id=uuid4().hex,
        inbox=GmailInbox(token) if token else FakeInbox.from_file(FAKE_INBOX, now),
        settings=settings,
        audit=AuditRepository(database),
        board=TaskBoard(TaskRepository(database)),
        now=now,
        workspace=_workspace() if token else FakeWorkspace.from_file(FAKE_SLACK, now),
    )


def _workspace() -> Workspace | None:
    """None if the user has not connected Slack: everything else must work without it."""
    try:
        sign_in = WindowsSlackStore().load()
    except SlackError as error:
        _fail(f"Slack is left out: {error}.")
        return None
    return SlackWorkspace(sign_in.token) if sign_in else None


def _run(question: str | None, *, fake: bool) -> int:
    """Answer the question, or write the briefing if there is none."""
    if (ready := _prepare(fake=fake)) is None:
        return 1
    settings, database = ready

    token = None if fake else AccessToken(WindowsSignInStore())
    run = _new_run(settings, database, token)
    run_id = run.run_id
    try:
        if question is None:
            _start_reading({Specialist.EMAIL}, token, run)
            text = _briefing(run, BriefingRepository(database), save=not fake)
        else:
            text = _answer(run, question, token)
    except (InboxError, SlackError) as error:
        return _fail(f"{error}.")
    except KeyboardInterrupt:
        return _fail(f"Stopped (run {run_id})")
    except Exception as error:
        return _fail(f"{_explain(error)} (run {run_id})")
    _print(text)
    _print(f"\nRun {run_id}, saved in {database_path(made_up=fake)}")
    return 0


def _shelves(run: Run, database: Database, token: AccessToken | None) -> list[Shelf]:
    """What can be searched. `token` is None for made-up data."""
    now = datetime.now().astimezone()
    mail = GmailInbox(token) if token else FakeInbox.from_file(FAKE_INBOX, now)
    shelves: list[Shelf] = [NoteShelf(NoteBook(database)), MailShelf(mail)]
    return [*shelves, SlackShelf(run.workspace)] if run.workspace else shelves


def _search(question: str, *, fake: bool) -> int:
    if (ready := _prepare(fake=fake)) is None:
        return 1
    settings, database = ready
    token = None if fake else AccessToken(WindowsSignInStore())
    run = _new_run(settings, database, token)
    index = SearchIndex(database, LocalEmbedder(settings, AuditRepository(database)))
    if fake and not index.days:
        index.turn_on(DAY_CHOICES[0])
    if not index.days:
        return _fail(
            "Search is off. Switch it on in Search on the home page: uv run harness --home"
        )
    try:
        shelves = _shelves(run, database, token)
        print("Looking for what is new...", flush=True)
        update = asyncio.run(index.update(shelves, run.now))
        for source, error in update.problems.items():
            print(f"Not up to date: {_SOURCES[source]}. {_explain(error)}")
        print(f"Asking {settings.model}...\n", flush=True)
        found, answer = asyncio.run(answer_from_search(run, question, index, shelves))
    except KeyboardInterrupt:
        return _fail(f"Stopped (run {run.run_id})")
    except Exception as error:
        return _fail(f"{_explain(error)} (run {run.run_id})")
    _print(render_found(found, answer, run.now))
    return 0


def render_found(found: FoundPassages, answer: SearchAnswer, now: datetime) -> str:
    """The answer, and the first words of each source."""
    if not found.passages:
        return "Nothing in your mail, Slack and notes fits this question."
    used = [found.passages[number] for number in answer.used]
    parts = [_line(answer.text) or NOTHING_FITS, *answer.warnings]
    parts += [_render_passage(passage, now) for passage in used or found.passages]
    parts += [
        f'Read this one yourself: "{_line(found.passages[number].title)}" may have text that gives orders to an AI.'
        for number in answer.doubtful
    ]
    if found.problems:
        parts.append("Not everything could be read again just now.")
    return "\n\n".join(parts)


def _render_passage(passage: FoundPassage, now: datetime) -> str:
    name, address = split_sender(passage.author)
    who = f" from {_line(name or address)}" if passage.author else ""
    return (
        f"[{_SOURCES[passage.source]}] {_line(passage.title)}{who}, {describe_time(passage.happened_at, now)}\n"
        f"  {textwrap.shorten(_line(passage.text), MAX_EXCERPT_CHARS)}"
    )


def _chat(*, fake: bool) -> int:
    """Questions until the user stops. A failed one does not end the chat."""
    if (ready := _prepare(fake=fake)) is None:
        return 1
    settings, database = ready
    token = None if fake else AccessToken(WindowsSignInStore())
    embedder = LocalEmbedder(settings, AuditRepository(database))
    memory = ChatMemory(ChatRepository(database), embedder, made_up=fake)
    book = NoteBook(database)
    print(f"Ask about your email, Slack or this week's AI news. {CHAT_COMMANDS}")
    explained, cleaned = False, date.today()
    while True:
        try:
            text = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if text == "/quit":
            return 0
        if text == "/forget":
            _forget(memory, database)
        elif text.split()[:1] == ["/remember"]:
            _remember(book, text.removeprefix("/remember"))
        elif text.startswith("/") and text.split()[0] != "/reply":
            print(CHAT_COMMANDS)
        elif len(text) > MAX_GOAL_CHARS:
            print(f"That is too long: {MAX_GOAL_CHARS} characters at most.")
        elif said := wants_to_remember(text):
            _remember(book, said)
        elif text:
            try:
                if cleaned != date.today():  # a chat can stay open for days
                    delete_old_records(database, retention_days())
                    cleaned = date.today()
                run = _new_run(settings, database, token)
                if text.startswith("/reply"):
                    _reply(run, text.removeprefix("/reply").strip())
                else:
                    _print(_answer(run, text, token, memory, for_chat(book.in_use())))
            except KeyboardInterrupt:
                _fail("Stopped.")
            except Exception as error:
                _fail(_explain(error))
            if memory.failure and not explained:
                explained = True
                print(f"\n{_no_memory(memory.failure, settings)}")


def _remember(book: NoteBook, text: str) -> None:
    """The user's own words, so nobody else can put something in here."""
    if not book.on:
        print("Not saved: memory is switched off. Switch it on in Profile on the home page.")
        return
    try:
        book.save(text, NoteKind.ME)
    except NoteError as error:
        print(f"Not saved: {error}.")
    except sqlite3.Error as error:
        print(f"Not saved: {type(error).__name__}.")
    else:
        _print(
            f'Saved: "{_line(text)}". You can change or delete it in Profile, Memory on the home page.'
        )


def _no_memory(error: ModelCallError, settings: LlmSettings) -> str:
    text = "Older chats were not searched, only the last answers of this one were used."
    if error.status_code == 404:
        return f"{text} To fix that, run: ollama pull {settings.embed_model}"
    return f"{text} The model {settings.embed_model} did not answer ({error.error_type})."


def _forget(memory: ChatMemory, database: Database) -> None:
    kind = "chats about the made-up inbox" if memory.made_up else "chats"
    try:
        if input(f"Delete all saved {kind}? Type yes: ").strip().lower() != "yes":
            print("Nothing was deleted.")
            return
    except (EOFError, KeyboardInterrupt):
        print("\nNothing was deleted.")
        return
    try:
        count = memory.forget()
        database.compact()  # else the text stays readable in the file
    except sqlite3.Error as error:
        _fail(f"The chats could not be deleted completely: {type(error).__name__}. Try again.")
    else:
        print(
            f"Deleted {count} saved answers. The questions, and the words that the agents searched for,"
            " stay in the list of past runs until they are too old. Your notes are kept: delete them in Profile, Memory on"
            " the home page."
        )


def _answer(
    run: Run,
    question: str,
    token: AccessToken | None,
    memory: ChatMemory | None = None,
    notes: str = "",
) -> str:
    """`token` is None for the made-up inbox and news. With a `memory`, the question is part of a chat. `notes` are for
    the chat agent."""
    if WANTS_REPLY.match(question):  # the agents could only say that they cannot write
        command = "/reply" if memory else "uv run harness --reply"
        return (
            f"To get a draft that you can copy, type {command} and a name, such as: {command} Sofia"
        )
    context = None
    if memory:
        try:
            context = asyncio.run(memory.context(run.run_id, question))
        except sqlite3.Error as error:
            print(f"Earlier chats could not be read: {type(error).__name__}.")
            context = ChatContext()
        context = context.model_copy(update={"notes": notes})
    if question == DEFAULT_QUESTION:  # it is always about email, and Slack if that is connected
        agents = [Specialist.EMAIL, *([Specialist.SLACK] if run.workspace else [])]
        plan = Plan(steps=[PlanStep(agent=agent, question=question) for agent in agents])
    else:
        print("Choosing who can answer that...", flush=True)
        plan = asyncio.run(make_plan(run, question, context))
    if not plan.steps:
        return NO_AGENT
    _start_reading(plan.agents, token, run)
    answer = asyncio.run(carry_out(run, plan, None if token else FAKE_NEWS, context))
    text = render_answer(answer, plan, run.now)
    if memory:
        try:
            memory.save(_turn(run, memory, question, plan, answer))
        except sqlite3.Error as error:
            text += f"\n\nThis answer could not be saved: {type(error).__name__}."
    return text


def _turn(run: Run, memory: ChatMemory, question: str, plan: Plan, answer: Answer) -> ChatTurn:
    parts = {step.agent: step.question for step in plan.steps}
    return ChatTurn(
        session_id=memory.session_id,
        run_id=run.run_id,
        asked_at=run.now,
        made_up=memory.made_up,
        question=question,
        email=email_part(answer.email, run.now) if answer.email else None,
        slack=slack_part(answer.slack, run.now) if answer.slack else None,
        news=news_part(parts[Specialist.NEWS], answer.news) if answer.news else None,
        chat=chat_part(answer.chat) if answer.chat else None,
    )


def _start_reading(agents: set[Specialist], token: AccessToken | None, run: Run) -> None:
    if token and agents == {Specialist.EMAIL}:
        token.get()  # a missing sign-in is explained now, not after a model call
    if agents == {Specialist.SLACK} and run.workspace is None:
        raise SlackSignInNeededError
    inbox, news = ("your Gmail inbox", "the AI news") if token else ("the made-up inbox", "news")
    names = {
        Specialist.EMAIL: inbox,
        Specialist.SLACK: "Slack" if token else "made-up Slack messages",
        Specialist.NEWS: news,
        Specialist.CHAT: "our chats",
    }
    places = " and ".join(name for agent, name in names.items() if agent in agents)
    print(f"Asking {run.settings.model} about {places}...\n", flush=True)


def _explain(error: Exception) -> str:
    """For the user. The message of an unknown error could quote an email, so only its name is used."""
    if isinstance(error, ModelCallError):
        if error.error_type == RunLimitError.__name__:
            return "Stopped, because this took too many steps or too long. Try a shorter question."
        return f"{error}. Is Ollama running, and is the model installed?"
    if isinstance(error, ToolError) and error.tool in ("search_slack", "read_slack"):
        return _SLACK_HELP.get(error.error_type, f"The Slack agent gave up: {error}")
    if isinstance(error, ToolError) and error.tool == "read_github":
        return f"The GitHub update failed: {error.error_type}"
    if isinstance(error, SlackOutputError):
        return f"The Slack agent gave up: {error}"
    if isinstance(error, ToolError):
        return _GMAIL_HELP.get(error.error_type, f"The email agent gave up: {error}")
    if isinstance(
        error, (InboxError, SlackError, GitHubError, CalendarError, VoiceError, OutboxError)
    ):
        return f"{error}."
    if isinstance(error, ChatOutputError):
        return f"The chat agent gave up: {error}"
    if isinstance(error, SearchOutputError):
        return f"The search agent gave up: {error}"
    if isinstance(error, ReplyOutputError):
        return f"The reply agent gave up: {error}"
    if isinstance(error, SummaryOutputError):
        return f"No summary: {error}."
    if isinstance(error, AgentOutputError):
        return f"The email agent gave up: {error}"
    if isinstance(error, NewsOutputError):
        return f"No summary: {error}."
    if isinstance(error, NewsError):
        return f"The news agent gave up: {error}"
    return f"The run failed: {type(error).__name__}"


def _voice(*, fake: bool) -> int:
    """Questions by voice until the user stops. A question can be typed too."""
    if (ready := _prepare(fake=fake)) is None:
        return 1
    settings, database = ready
    kit = _voice_kit()
    if kit is None:
        return _fail("The voice works on Windows only.")
    if not kit.models.state().ready:
        return _fail("Voice is off. Switch it on in Talk on the home page: uv run harness --home")
    token = None if fake else AccessToken(WindowsSignInStore())
    while True:
        try:
            typed = input("\nPress Enter and speak, or type a question (/quit stops): ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if typed == "/quit":
            return 0
        if len(typed) > MAX_GOAL_CHARS:
            print(f"That is too long: {MAX_GOAL_CHARS} characters at most.")
            continue
        stop = Event()
        try:
            if not typed:
                print("Listening...", flush=True)
                typed = hear_question(kit, stop)[:MAX_GOAL_CHARS]
                _print(f"You said: {typed}")
            print("Asking the agents...\n", flush=True)
            run = _new_run(settings, database, token)
            if wants_briefing(typed):
                briefing, _ = _make_briefing(run, BriefingRepository(database), save=not fake)
                said = say_briefing(briefing)
            else:
                news = FAKE_NEWS if fake else None
                said = asyncio.run(answer_aloud(run, typed, _explain, news))
            _print("\n".join(said.lines))
            read_aloud(kit, said.lines, stop)
        except KeyboardInterrupt:
            stop.set()
            _fail("Stopped.")
        except Exception as error:
            _fail(_explain(error))


def _voice_kit() -> VoiceKit | None:
    """None if this PC has no sound that the harness can use."""
    if not has_sound():
        return None
    folder = voice_folder()
    return VoiceKit(VoiceModels(folder), LocalSpeech(folder), microphone, play)


def _reply_once(words: str, *, fake: bool) -> int:
    if (ready := _prepare(fake=fake)) is None:
        return 1
    settings, database = ready
    run = _new_run(settings, database, None if fake else AccessToken(WindowsSignInStore()))
    try:
        _reply(run, words)
    except KeyboardInterrupt:
        return _fail("Stopped.")
    except Exception as error:
        return _fail(f"{_explain(error)} (run {run.run_id})")
    return 0


def _reply(run: Run, words: str) -> None:
    """The user picks an email, says roughly what to answer, and changes the draft until it fits."""
    print("Looking for the email...\n", flush=True)
    emails, not_read = asyncio.run(emails_to_answer(run, words))
    if not emails:
        where = (
            f"with these words in the last {MAX_DAYS} days"
            if words
            else f"from a person in the last {RECENT_DAYS} days"
        )
        print(f"There is no email {where}.")
        if not_read:
            print(_NOT_READ.format(not_read))
        return
    shown = emails[:MAX_REPLY_CHOICES]
    _print(render_choices(shown, run.now))
    if len(emails) > len(shown) or not words:
        print(
            "\nNot in the list? Add a name or topic, such as: --reply Sofia (in a chat: /reply Sofia)"
        )
    if not_read:
        print(_NOT_READ.format(not_read))
    if (email := _pick(shown, "Number of the email to answer")) is None:
        return
    if is_withheld(email):
        print(WITHHELD_NOTE)
        return
    _print(f"\n{render_email(email)}")
    wish = _type_line("\nYour rough idea, such as: yes, but only after Friday (Enter for none): ")
    if wish is None:
        return
    writer = ReplyWriter(run, email)
    print(f"\nWriting with {run.settings.model}...\n", flush=True)
    draft = asyncio.run(writer.write(wish))
    _print(render_draft(draft))
    question = (
        f"\nWhat should change? ({'c copies the draft, ' if can_copy() else ''}Enter stops): "
    )
    while wish := _type_line(question):
        if wish.lower() in ("q", "quit", "/quit"):
            return
        if wish.lower() in ("c", "copy"):
            try:
                copy(draft.text)
                print("Copied. Paste it into your reply in Gmail with Ctrl+V.")
            except ClipboardError as error:
                _fail(
                    f"Not copied: {error}. Select the text above and press Ctrl+C instead. That can end up in the clipboard history."
                )
            continue
        print("\nWriting again...\n", flush=True)
        try:
            before, draft = draft, asyncio.run(writer.write(wish))
        except (ModelCallError, ReplyOutputError) as error:
            _fail(f"{_explain(error)} The last draft still counts.")
        else:
            _print(render_draft(draft))
            if draft.text == before.text:
                print(
                    "The model changed nothing. Say it in other words, or change the text in Gmail."
                )


def _type_line(prompt: str) -> str | None:
    """None if there is no keyboard. Asks again if the text is too long."""
    while True:
        try:
            text = input(prompt).strip()
        except EOFError:
            print()
            return None
        if len(text) <= MAX_GOAL_CHARS:
            return text
        print(f"That is too long: {MAX_GOAL_CHARS} characters at most.")


def render_choices(emails: Sequence[Email], now: datetime) -> str:
    return "\n".join(
        f"{number:>2}. {_line(email.sender)}\n    {_line(email.subject)}, {describe_time(email.received_at, now)}"
        for number, email in enumerate(emails, 1)
    )


def render_email(email: Email) -> str:
    """With a bar in front of each line, so that the email cannot pose as our own text."""
    text = email.body[:MAX_SHOWN_CHARS]
    if len(email.body) > MAX_SHOWN_CHARS:
        text += "\n[...] The rest is in Gmail. The model reads more of it than is shown here."
    head = [f"From: {_line(email.sender)}", f"Subject: {_line(email.subject)}", ""]
    lines = [
        part for line in [*head, *text.splitlines()] for part in textwrap.wrap(line, 90) or [""]
    ]
    return "\n".join(f"  | {line}".rstrip() for line in lines)


def render_draft(draft: ReplyDraft) -> str:
    """The notes stand apart from the draft, so that they are not copied with it."""
    rule = "-" * 60
    return "\n".join([rule, draft.text, rule, *draft_notes(draft)])


def _briefing(run: Run, briefings: BriefingRepository, *, save: bool) -> str:
    briefing, problem = _make_briefing(run, briefings, save=save)
    text = to_markdown(briefing)
    return f"{text}\n- This briefing could not be saved: {problem}." if problem else text


def _make_briefing(
    run: Run, briefings: BriefingRepository, *, save: bool
) -> tuple[Briefing, str | None]:
    """Also returns why it could not be saved. Made-up briefings are not saved, because they would replace a real one."""
    today = run.now.date()
    last = briefings.last_day_before(today) if save else None
    briefing = asyncio.run(write_briefing(run, briefing_days(today, last)))
    if save:
        try:
            briefings.save(briefing)
        except sqlite3.Error as error:
            return briefing, type(error).__name__
    return briefing, None


def briefing_days(today: date, last: date | None) -> int:
    """From the day of the last briefing until today, but at least yesterday and at most a week."""
    days = (today - last).days + 1 if last else 2
    return min(max(days, 2), MAX_BRIEFING_DAYS)


def _news(fake_folder: Path | None) -> int:
    """Headlines first. A summary, and with it the model, only when the user picks one."""
    if (ready := _prepare(fake=fake_folder is not None)) is None:
        return 1
    settings, database = ready

    run_id = uuid4().hex
    audit, board = AuditRepository(database), TaskBoard(TaskRepository(database))

    async def summarize(news: NewsClient, headline: Headline) -> NewsSummary | None:
        article = await news.read_article(headline.id)
        if not article.text:
            return None
        return await summarize_article(
            article, run_id=run_id, settings=settings, audit=audit, board=board
        )

    print("Getting the AI news...\n", flush=True)
    try:
        # The news server lives in the portal's thread, so this one can wait for the keyboard.
        with (
            start_blocking_portal() as portal,
            portal.wrap_async_context_manager(open_news(audit, run_id, fake_folder)) as news,
        ):
            # Errors are handled in here: on their way out, the portal would wrap them in groups.
            try:
                found = _wait_for(portal, news.list_headlines)
                _print(render_headlines(found, datetime.now().astimezone()))
                if not found.headlines:
                    return 1 if found.failed_sources else 0
                while headline := _pick(found.headlines, "Number for a summary"):
                    print(f"\nReading and summarizing with {settings.model}...\n", flush=True)
                    try:
                        summary = _wait_for(portal, partial(summarize, news, headline))
                    except ModelCallError as error:
                        _fail(f"{error}. Is Ollama running, and is the model installed?")
                    except (NewsError, NewsOutputError) as error:
                        _fail(f"No summary: {error}.")
                    else:
                        no_text = f"The site does not let the harness read this one: {headline.url}"
                        _print(render_summary(summary) if summary else no_text)
                return 0
            except KeyboardInterrupt:
                return _fail("Stopped.")
            except Exception as error:
                return _fail(f"The run failed: {type(error).__name__} (run {run_id})")
    except KeyboardInterrupt:
        return _fail("Stopped.")
    except Exception as error:
        return _fail(f"The news server did not start: {type(error).__name__} (run {run_id})")


def _github(*, fake: bool, page: bool) -> int:
    """No model is asked. As a page, it runs without a terminal, so problems go on the page too."""
    now = datetime.now().astimezone()
    try:
        load_env()
        keep_days = retention_days()
    except ValueError as error:  # these messages never quote a value
        return _github_failed(f"Settings problem: {error}", now, fake=fake, page=page)
    if (database := _open_database(keep_days, fake=fake)) is None:
        return _github_failed("The harness cannot use its database.", now, fake=fake, page=page)
    github = FakeGitHub(FAKE_GITHUB) if fake else RealGitHub(WindowsTokenStore())
    try:
        update = collect_updates(github, database, now, daily=page)
        if page:
            _open_github_page(to_page(update, made_up=fake), fake=fake)
        else:
            _print(to_text(update))
    except GitHubError as error:
        return _github_failed(f"{error}.", now, fake=fake, page=page)
    except KeyboardInterrupt:
        return _fail("Stopped.")
    except Exception as error:  # the message could quote a private title
        return _github_failed(
            f"The update failed: {type(error).__name__}", now, fake=fake, page=page
        )
    return 0


def _github_failed(message: str, now: datetime, *, fake: bool, page: bool) -> int:
    if page:
        with suppress(OSError):
            _open_github_page(error_page(message, now), fake=fake)
    return _fail(message)


def _github_page_path(*, fake: bool) -> Path:
    name = "github-update-demo.html" if fake else "github-update.html"
    return database_path().with_name(name)


def _delete_old_github_page(keep_days: int, *, fake: bool) -> None:
    path = _github_page_path(fake=fake)
    if path.exists() and time.time() - path.stat().st_mtime > keep_days * 24 * 3600:
        path.unlink()


def _open_github_page(html: str, *, fake: bool) -> None:
    """There is only ever one page: each update replaces the one before."""
    path = _github_page_path(fake=fake)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html, encoding="utf-8")
    webbrowser.open(path.as_uri())


def _github_daily(text: str) -> int:
    try:
        if text.lower() == "off":
            stop_daily()
            print("The daily GitHub update is off.")
            return 0
        start = next_start(text, datetime.now())
        if WindowsTokenStore().load() is None:
            return _fail("Connect GitHub first. Run: uv run harness --github-login")
        start_daily(start)
    except (DailyError, GitHubError) as error:
        return _fail(f"{error}.")
    print(
        f"Every day at {start:%H:%M}, your GitHub update opens in the browser, first on {start:%A %Y-%m-%d}."
        " If the PC is off or asleep then, it opens soon after you are back."
        "\nAnother time: run this again. To stop it: uv run harness --github-daily off"
    )
    return 0


def _github_sign_in() -> int:
    print(
        "GitHub opens in your browser with the form for a new token, which can only read."
        " Under 'Repository access', choose 'All repositories'. Then create the token and copy it."
        f"\nIf the browser does not open, go to:\n{NEW_TOKEN_URL}\n",
        flush=True,
    )
    webbrowser.open(NEW_TOKEN_URL)
    try:
        token = getpass.getpass("Paste the token here (it stays invisible) and press Enter: ")
        login = log_in_to_github(token.strip(), WindowsTokenStore())
    except GitHubError as error:
        return _fail(f"{error}.")
    except (EOFError, KeyboardInterrupt):
        return _fail("Stopped.")
    _print(f"Connected to GitHub as {login}. Now try: uv run harness --github")
    return 0


def _github_sign_out() -> int:
    try:
        WindowsTokenStore().delete()  # first, so that no other problem can leave it here
    except GitHubError as error:
        return _fail(f"{error}.")
    print(
        "The GitHub token is deleted from this computer. To end it for good, also delete it at"
        " https://github.com/settings/personal-access-tokens"
        "\nIf you have a daily update, stop it with: uv run harness --github-daily off"
    )
    try:
        load_env()
        _github_page_path(fake=False).unlink(missing_ok=True)
    except (OSError, ValueError) as error:
        return _fail(f"But the last update page could not be deleted: {type(error).__name__}")
    return 0


def _dashboard(*, fake: bool) -> int:
    try:
        load_env()
        keep_days = retention_days()
    except ValueError as error:  # these messages never quote a value
        return _fail(f"Settings problem: {error}")
    if (database := _open_database(keep_days, fake=fake)) is None:
        return 1
    try:
        serve(database, partial(_open_dashboard, fake=fake), demo=fake)
    except KeyboardInterrupt:
        print("Dashboard closed.")
    except (OSError, sqlite3.Error) as error:
        return _fail(f"The dashboard could not start: {type(error).__name__}")
    return 0


def _open_dashboard(url: str, *, fake: bool) -> None:
    about = (
        "All runs in it are made up, so you can show it to others."
        if fake
        else "Keep this link to yourself: it shows your data. To show the dashboard to others, add --fake."
    )
    print(
        "The dashboard opens in your browser. If it does not, go to:\n"
        f"{url}\n\n{about} Press Ctrl+C to close the dashboard.",
        flush=True,
    )
    webbrowser.open(url)


def home_without_terminal(opened: Callable[[str], None], *, fake: bool) -> int:
    """For the desktop icon. `opened` gets the link, which holds the key. Problems go to stderr."""
    with _quiet_adk():
        return _home(fake=fake, opened=opened)


def _home(*, fake: bool, opened: Callable[[str], None] | None = None) -> int:
    if (ready := _prepare(fake=fake)) is None:
        return 1
    settings, database = ready
    gmail, github = WindowsSignInStore(), WindowsTokenStore()
    gmail_token = AccessToken(gmail)
    token = None if fake else gmail_token
    calendar = calendar_store()
    events_token = calendar_token(calendar)
    sending = sending_store()
    send_token = sending_token(sending)
    saved = SettingsRepository(database)
    # Sorting the mail failed without the model, so it is done as soon as that is there.
    ai = ModelSetup(settings, on_ready=lambda: desk.refresh(Card.MAILS))
    ai.model = saved.get(CHOSEN_MODEL) or ai.model

    def new_run() -> Run:
        """With the model that the user has chosen by now."""
        chosen = LlmSettings(**{**settings.model_dump(), "model": f"ollama_chat/{ai.model}"})
        return _new_run(with_options(chosen, desk.technical), database, token)

    # Its model stays the one of the installation, because the index is made with it.
    embedder = LocalEmbedder(settings, AuditRepository(database))
    search_ai = ModelSetup(settings, on_ready=lambda: desk.update_search())
    search_ai.model = settings.embed_model
    accounts = real_accounts(
        gmail=gmail,
        token=gmail_token,
        calendar=calendar,
        calendar_token=events_token,
        sending=sending,
        sending_token=send_token,
        secrets=secrets_dir(),
        slack=WindowsSlackStore(),
        github=github,
        settings=saved,
        forget_github_page=lambda: _github_page_path(fake=False).unlink(missing_ok=True),
    )
    try:
        with start_blocking_portal() as portal:
            desk = Desk(
                Sources(
                    new_run=new_run,
                    github=FakeGitHub(FAKE_GITHUB) if fake else RealGitHub(github),
                    calendar=FakeCalendar(FAKE_CALENDAR, datetime.now().astimezone())
                    if fake
                    else GoogleCalendar(calendar, token=events_token),
                    database=database,
                    portal=portal,
                    explain=_explain,
                    fake_news=FAKE_NEWS if fake else None,
                    outbox=FakeOutbox() if fake else GmailOutbox(send_token),
                    outside=_outside_news(database, fake=fake),
                    search=SearchIndex(database, embedder),
                    shelves=lambda: _shelves(new_run(), database, token),
                    slack_pause_s=0 if fake else 60,
                    voice=_voice_kit(),
                    write_briefing=lambda run: _make_briefing(
                        run, BriefingRepository(database), save=not fake
                    )[0],
                    clean=lambda: _clean(database),
                    delete_records=partial(_delete_records, database, fake=fake),
                    accounts=fake_accounts(accounts) if fake else accounts,
                    open_browser=webbrowser.open,
                    first_settings=HomeSettings(name="Om") if fake else HomeSettings(),
                )
            )
            notices = Notices(desk, notify)
            if can_notify():
                desk.changed = notices.check

            def show_link(url: str) -> None:
                notices.url = urljoin(url, "/")  # without the key
                if opened:
                    opened(url)
                else:
                    _open_home(url, fake=fake)

            desk.refresh()
            desk.keep_updated()
            startup = Startup(starts_with_windows, set_start_with_windows)
            home = Home(
                desk,
                copy=copy if can_copy() else None,
                made_up=fake,
                test_notice=partial(_try_notice, notices) if can_notify() else None,
                llm=settings,
                ai=ai,
                search_ai=search_ai,
                pc=look_at_pc(),
                save_model=partial(saved.set, CHOSEN_MODEL),
                # Windows would start the real app, so made-up data does not offer it.
                startup=startup if can_start_with_windows() and not fake else None,
                close=_close_soon,
            )
            serve_home(home, show_link)
    # Out here: an exception makes the portal stop the news server instead of waiting for it.
    except KeyboardInterrupt:
        print("Home page closed.")
    except Exception as error:
        return _fail(f"The home page could not start: {type(error).__name__}")
    return 0


def _outside_news(database: Database, *, fake: bool) -> OutsideNews:
    sends = OutsideRepository(database)
    if fake:
        return OutsideNews(MemoryKeyStore(), sends, pretend_to_ask, pretend_to_connect)
    return OutsideNews(WindowsKeyStore(), sends)


def _try_notice(notices: Notices) -> str:
    try:
        notify("This is a test", "New important mail will show up like this.", notices.url)
    except NotificationError as error:
        return f"{error}."
    return "The test pop-up is on its way."


def _delete_records(database: Database, *, fake: bool) -> None:
    delete_old_records(database, days=-1)  # also what was written just now
    if not fake:
        _github_page_path(fake=False).unlink(missing_ok=True)


def _close_soon() -> None:
    """Like Ctrl+C, but after the browser got its last page."""
    Timer(1, _thread.interrupt_main).start()


def _clean(database: Database) -> None:
    delete_old_records(database, retention_days())


def _open_home(url: str, *, fake: bool) -> None:
    about = (
        "Everything in it is made up, so you can show it to others."
        if fake
        else "Keep this link to yourself: it shows your mail and messages."
    )
    print(
        "Your home page opens in your browser. If it does not, go to:\n"
        f"{url}\n\n{about} Keep this window open, and press Ctrl+C to close the page.",
        flush=True,
    )
    webbrowser.open(url)


def _wait_for[T](portal: BlockingPortal, work: Callable[[], Awaitable[T]]) -> T:
    """Wakes up often, because Windows ignores Ctrl+C during one long wait."""
    future = portal.start_task_soon(work)
    try:
        while not future.done():
            wait([future], timeout=0.2)
    except KeyboardInterrupt:
        future.cancel()
        raise
    return future.result()


def _pick[T](items: Sequence[T], what: str) -> T | None:
    """Ask for a number until it fits. None if the user is done, or if there is no keyboard."""
    while True:
        try:
            text = input(f"\n{what} (1-{len(items)}), or Enter to stop: ").strip()
        except EOFError:
            print()
            return None
        if text.lower() in ("", "q"):
            return None
        if text.isascii() and text.isdigit() and 1 <= int(text[:6]) <= len(items):
            return items[int(text[:6]) - 1]


def render_headlines(found: HeadlineList, now: datetime) -> str:
    lines = [
        f"{number:>2}. {_line(item.title)}\n    {item.source}, {describe_time(item.published_at, now)}"
        for number, item in enumerate(found.headlines, 1)
    ]
    if not lines:
        lines.append("No AI news found." if not found.failed_sources else "No news site answered.")
    if found.failed_sources:
        lines.append(f"\nCould not read: {', '.join(found.failed_sources)}")
    return "\n".join(lines)


def render_summary(result: NewsSummary) -> str:
    lines = [_line(result.headline.title), "", _line(result.summary)]
    if result.points:
        lines += ["", *(f"- {_line(point)}" for point in result.points)]
    if result.maybe_partial:
        lines += ["", "The site gave only a short text, so this may miss most of the article."]
    if result.cut:
        lines += ["", "The article is long: only its first part was summarized."]
    for note in result.notes:
        lines += ["", note]
    return "\n".join([*lines, "", f"{result.headline.source}: {_line(result.headline.url)}"])


def render_answer(answer: Answer, plan: Plan, now: datetime) -> str:
    """One part per agent, in the order of the plan. No model sees the parts together."""
    parts = []
    for step in plan.steps:
        # The chat agent may have passed its part on to the email agent.
        asked_email = step.agent is Specialist.EMAIL or (
            step.agent is Specialist.CHAT and not answer.chat
        )
        name = _NAMES[Specialist.EMAIL if asked_email and answer.email else step.agent]
        if asked_email and answer.email and step.agent not in answer.failures:
            text = f"{render(answer.email, now)}\n\nConfidence: {answer.email.confidence}."
        elif step.agent is Specialist.SLACK and answer.slack:
            text = render_slack(answer.slack, now)
        elif step.agent is Specialist.NEWS and answer.news:
            text = render_news(answer.news, now)
        elif step.agent is Specialist.CHAT and answer.chat:
            text = render_chat(answer.chat)
        else:
            text = f"No answer. {_explain(answer.failures[step.agent])}"
        if len(plan.steps) > 1:
            text = f"== {name} ==\n\n{text}"
        parts.append(text)
    if plan.not_covered:
        parts.append(f"Not answered, because no agent can look it up: {_line(plan.not_covered)}")
    if plan.fallback:
        parts.append("The planner gave no usable plan, so only your email was searched.")
    return "\n\n".join(parts)


def render_chat(result: ChatAnswer) -> str:
    """Says where the answer comes from, because a small model can sound sure of anything."""
    note = "From our chats and what the model knows. No email, Slack or news was searched."
    if result.new_number:
        note += " A number in it is not from our chats, so check it."
    return f"{_line(result.answer)}\n\n{note}"


def render_slack(result: SlackResult, now: datetime) -> str:
    sources = {source.conversation_id: source for source in result.sources}
    parts = [_line(result.answer)]
    for item in result.items:
        source = sources[item.conversation_id]
        place = f"{_line(source.name)}{' (thread)' if source.kind == 'thread' else ''}"
        parts.append(
            f"[{item.category}] {place}\n  Last message {describe_time(source.last_at, now)}\n"
            f"  {_line(item.summary)}"
        )
    if result.left_out:
        parts.append(f"Not read, or only in part: {result.left_out} more conversations.")
    parts += [
        f'Read this one yourself: "{_line(sources[doubtful].name)}" may have a message that gives orders to an'
        " AI. It can have changed what is said here, or what is missing."
        for doubtful in result.doubtful
    ]
    return "\n\n".join([*parts, *result.warnings, f"Confidence: {result.confidence}."])


def render_news(result: NewsAnswer, now: datetime) -> str:
    parts = [render_summary(summary) for summary in result.summaries]
    if result.headlines:
        lines = ["Other headlines that fit:"] if parts else []
        for item in result.headlines:
            when = describe_time(item.published_at, now)
            lines.append(f"- {_line(item.title)}\n  {item.source}, {when}\n  {_line(item.url)}")
        parts.append("\n".join(lines))
    if not parts:
        fits = f"None of the {result.listed} AI headlines of the last 7 days fits your question."
        none = "No news site answered." if result.failed_sources else "No AI news found."
        parts.append(fits if result.listed else none)
    if result.failed_sources:
        parts.append(f"Could not read: {', '.join(result.failed_sources)}")
    return "\n\n".join([*parts, *result.warnings])


def render(result: EmailResult, now: datetime) -> str:
    sources = {source.email_id: source for source in result.sources}
    lines = [_line(result.answer)]
    junk = [item for item in result.items if item.category is EmailCategory.JUNK]
    others = {item.category for item in result.items} - {
        EmailCategory.JUNK,
        EmailCategory.SUSPICIOUS,
    }
    if not others:  # the question was about adverts
        junk = []
    for item in result.items:
        if item in junk:
            continue
        source = sources[item.email_id]
        lines += [
            "",
            f"[{item.category}] {_line(source.subject)}",
            f"  From {_line(source.sender)}, {describe_time(source.received_at, now)}",
            f"  {_line(item.summary)}",
        ]
        if item.deadline:
            lines.append(f'  Deadline in the email: "{_line(item.deadline)}"')
    if junk:
        subjects = "; ".join(_line(sources[item.email_id].subject) for item in junk)
        lines += ["", f"Sorted as junk: {subjects}"]
    for note in notes(result):
        lines += ["", _line(note)]
    return "\n".join(lines)


def _line(text: str) -> str:
    """On one line, so text from an email cannot pose as another entry."""
    return " ".join(text.split())


def _print(text: str) -> None:
    """Print without control characters, which could restyle or rewrite the terminal."""
    clean = "".join(char if char.isprintable() or char == "\n" else " " for char in text)
    encoding = (
        sys.stdout.encoding or "utf-8"
    )  # an older Windows console cannot show every character
    print(clean.encode(encoding, errors="replace").decode(encoding))


def _fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
