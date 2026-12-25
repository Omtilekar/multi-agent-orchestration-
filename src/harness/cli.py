"""The `harness` command: ask one question, get one answer. Also signs in to Gmail."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sqlite3
import sys
import webbrowser
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from uuid import uuid4

from harness.agents.flow import answer_question, write_briefing
from harness.agents.markdown import notes, to_markdown
from harness.agents.run import AgentOutputError, Run
from harness.connectors.gmail import (
    AccessToken,
    FakeInbox,
    GmailInbox,
    Inbox,
    InboxError,
    WindowsSignInStore,
    log_in,
    log_out,
    secrets_dir,
)
from harness.connectors.gmail.google import (
    GmailAnswerUnreadableError,
    GmailBusyError,
    GmailRefusedError,
    GmailSignInNeededError,
    GmailUnreachableError,
)
from harness.connectors.gmail.tools import describe_time
from harness.core.errors import ToolError
from harness.core.retention import delete_old_records, retention_days
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings, ModelCallError
from harness.schemas import MAX_GOAL_CHARS, EmailCategory, EmailResult
from harness.storage import (
    AuditRepository,
    BriefingRepository,
    Database,
    TaskRepository,
    database_path,
)
from harness.storage.database import PROJECT_ROOT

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
FAKE_INBOX = PROJECT_ROOT / "tests" / "fixtures" / "emails" / "inbox.json"


DEFAULT_QUESTION = "What needs my attention?"
MAX_BRIEFING_DAYS = 7


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="harness", description="Ask the email agent about your Gmail inbox. It can only read."
    )
    parser.add_argument("question", nargs="?", help=f"default: {DEFAULT_QUESTION}")
    parser.add_argument("--fake", action="store_true", help="use the made-up inbox")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--briefing",
        action="store_true",
        help="write the daily briefing: your email since the last one, at least since yesterday",
    )
    mode.add_argument("--login", action="store_true", help="sign in to Gmail")
    mode.add_argument("--logout", action="store_true", help="forget the Gmail sign-in")
    mode.add_argument(
        "--check", action="store_true", help="test the Gmail connection; shows no email text"
    )
    args = parser.parse_args(argv)
    if args.check:
        return _check_gmail()
    if args.login or args.logout:
        return _sign_in() if args.login else _sign_out()
    if args.briefing:
        if args.question is not None:
            parser.error("--briefing takes no question")
        with _quiet_adk():
            return _run(None, fake=args.fake)
    question: str = (DEFAULT_QUESTION if args.question is None else args.question).strip()
    if not 0 < len(question) <= MAX_GOAL_CHARS:
        parser.error(f"the question must have 1 to {MAX_GOAL_CHARS} characters")

    with _quiet_adk():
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


def _open_browser(url: str) -> None:
    print(f"Sign in with Google in your browser. If it does not open, go to:\n{url}\n", flush=True)
    webbrowser.open(url)


def _sign_out() -> int:
    try:
        told_google = log_out(WindowsSignInStore())
    except InboxError as error:
        return _fail(f"{error}.")
    print("Signed out. The Gmail sign-in is deleted from this computer.")
    if not told_google:
        print(
            "Google could not be told. Remove the access at https://myaccount.google.com/connections"
        )
    return 0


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


def _run(question: str | None, *, fake: bool) -> int:
    """Answer the question, or write the briefing if there is none."""
    try:
        load_env()
        settings = LlmSettings.from_env()
        keep_days = retention_days()
    except ValueError as error:  # these messages never quote a value
        return _fail(f"Settings problem: {error}")

    try:
        database = Database(database_path())
        delete_old_records(database, keep_days)
    except (OSError, sqlite3.Error) as error:
        return _fail(f"Cannot use the database {database_path()}: {type(error).__name__}")

    now = datetime.now().astimezone()
    inbox: Inbox
    if fake:
        inbox = FakeInbox.from_file(FAKE_INBOX, now)
    else:
        token = AccessToken(WindowsSignInStore())
        try:
            token.get()  # a missing sign-in is explained now, not after a model call
        except InboxError as error:
            return _fail(f"{error}.")
        except KeyboardInterrupt:
            return _fail("Stopped.")
        inbox = GmailInbox(token)

    run_id = uuid4().hex
    run = Run(
        run_id=run_id,
        inbox=inbox,
        settings=settings,
        audit=AuditRepository(database),
        board=TaskBoard(TaskRepository(database)),
        now=now,
    )
    print(
        f"Asking {settings.model} about {'the made-up' if fake else 'your Gmail'} inbox...\n",
        flush=True,
    )
    try:
        if question is None:
            text = _briefing(run, BriefingRepository(database), save=not fake)
        else:
            result = asyncio.run(answer_question(run, question))
            text = f"{render(result, now)}\n\nConfidence: {result.confidence}."
    except ModelCallError as error:
        return _fail(f"{error}. Is Ollama running, and is the model installed? (run {run_id})")
    except ToolError as error:
        help_text = _GMAIL_HELP.get(error.error_type, f"The email agent gave up: {error}")
        return _fail(f"{help_text} (run {run_id})")
    except AgentOutputError as error:
        return _fail(f"The email agent gave up: {error} (run {run_id})")
    except KeyboardInterrupt:
        return _fail(f"Stopped (run {run_id})")
    except Exception as error:  # the message could quote an email
        return _fail(f"The run failed: {type(error).__name__} (run {run_id})")
    _print(text)
    _print(f"\nRun {run_id}, saved in {database_path()}")
    return 0


def _briefing(run: Run, briefings: BriefingRepository, *, save: bool) -> str:
    """Made-up briefings are not saved, because they would replace a real one."""
    today = run.now.date()
    last = briefings.last_day_before(today) if save else None
    briefing = asyncio.run(write_briefing(run, briefing_days(today, last)))
    text = to_markdown(briefing)
    if save:
        try:
            briefings.save(briefing)
        except sqlite3.Error as error:
            text += f"\n- This briefing could not be saved: {type(error).__name__}."
    return text


def briefing_days(today: date, last: date | None) -> int:
    """From the day of the last briefing until today, but at least yesterday and at most a week."""
    days = (today - last).days + 1 if last else 2
    return min(max(days, 2), MAX_BRIEFING_DAYS)


def render(result: EmailResult, now: datetime) -> str:
    sources = {source.email_id: source for source in result.sources}
    lines = [_line(result.answer)]
    junk = [item for item in result.items if item.category is EmailCategory.JUNK]
    if len(junk) == len(result.items):  # the question was about adverts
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
