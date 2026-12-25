"""The email agent through ADK, LiteLLM and HTTP, against a stub Ollama with recorded replies."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
import traceback
from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from harness import cli
from harness.agents.critic import MAX_RETRIES, ONLY_WITHHELD, WITHHELD_SUMMARY
from harness.agents.email import MAX_OUTPUT_TOKENS
from harness.agents.flow import answer_question, write_briefing
from harness.agents.markdown import to_markdown
from harness.agents.run import AgentOutputError, Run
from harness.connectors.gmail import FakeInbox, InboxError
from harness.connectors.gmail.google import GmailBusyError
from harness.core.errors import ToolError
from harness.core.guard import MAX_MODEL_CALLS, Budget
from harness.core.task_board import TaskBoard
from harness.llm import LlmSettings, ModelCallError
from harness.schemas import (
    Briefing,
    Email,
    EmailCategory,
    EmailResult,
    FoundEmails,
    ModelCallStatus,
    Task,
    TaskStatus,
    ToolCallStatus,
)
from harness.storage import (
    AuditRepository,
    BriefingRepository,
    Database,
    HistoryRepository,
    TaskRepository,
)

MAX_ATTEMPTS = 1 + MAX_RETRIES
NOW = datetime(2027, 3, 9, 9, 30, tzinfo=timezone(timedelta(hours=-5)))
QUESTION = "What needs my attention?"
SUMMARY = "summary-fixture-22c4"

Reply = dict[str, Any]


def call(tool: str, **args: Any) -> Reply:
    return {"content": "", "tool_calls": [{"function": {"name": tool, "arguments": args}}]}


def report(*numbers: int, **changes: Any) -> dict[str, Any]:
    items = [{"email": n, "category": "urgent", "summary": SUMMARY} for n in numbers]
    return {"answer": "Call the school.", "items": items, "confidence": "high", **changes}


SEARCH = call("search_emails", days=7)
ANSWER = call("set_model_response", **report(1))


def flags(database: Database) -> list[tuple[str, str | None]]:
    entries = HistoryRepository(database).run_flags("run-1")
    return [(entry.flag.kind.value, entry.flag.email_id) for entry in entries]


class StubOllama(HTTPServer):
    """Sends `replies` to the email agent in order, repeating the last one. A number is sent as an HTTP
    error. The critic and synthesizer agents have replies of their own."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), StubHandler)
        self.replies: list[Reply | int] = [SEARCH, ANSWER]
        self.requests: list[dict[str, Any]] = []
        self.critic: list[Reply | int] = [{"content": '{"orders_to_ai": []}'}]
        self.critic_requests: list[dict[str, Any]] = []
        self.synthesizer: list[Reply | int] = [
            {"content": '{"overview": "Call the school first."}'}
        ]
        self.synthesizer_requests: list[dict[str, Any]] = []

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"


class StubHandler(BaseHTTPRequestHandler):
    server: StubOllama

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        reply: Reply | int = {}
        if "messages" in request:  # LiteLLM may also ask for model details
            system = request["messages"][0]["content"]
            stub = self.server
            replies, requests = stub.replies, stub.requests
            if "You check emails" in system:
                replies, requests = stub.critic, stub.critic_requests
            elif "You write the opening" in system:
                replies, requests = stub.synthesizer, stub.synthesizer_requests
            requests.append(request)
            reply = replies.pop(0) if len(replies) > 1 else replies[0]
        failed = isinstance(reply, int)
        answer = {
            "model": "fake",
            "created_at": "2026-01-01T00:00:00Z",
            "message": {"role": "assistant", **({} if isinstance(reply, int) else reply)},
            "done": True,
            "done_reason": "stop",
            "prompt_eval_count": 3,
            "eval_count": 1,
        }
        body = json.dumps(request if failed else answer).encode()  # errors echo the prompt
        self.send_response(reply if isinstance(reply, int) else 200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:
        pass


@pytest.fixture
def ollama() -> Iterator[StubOllama]:
    stub = StubOllama()
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    yield stub
    stub.shutdown()
    stub.server_close()


@pytest.fixture
def database(tmp_path: Path) -> Database:
    return Database(tmp_path / "demo.db")


@pytest.fixture
def new_run(ollama: StubOllama, database: Database, fixtures_dir: Path) -> Callable[..., Run]:
    def make(inbox: Any = None, **settings: Any) -> Run:
        return Run(
            run_id="run-1",
            inbox=inbox or FakeInbox.from_file(fixtures_dir / "emails" / "inbox.json", NOW),
            settings=LlmSettings(
                model="ollama_chat/fake", api_base=ollama.url, timeout_s=15, **settings
            ),
            audit=AuditRepository(database),
            board=TaskBoard(TaskRepository(database)),
            now=NOW,
        )

    return make


@pytest.fixture
def ask(new_run: Callable[..., Run]) -> Callable[..., EmailResult]:
    def run(inbox: Any = None, **settings: Any) -> EmailResult:
        return asyncio.run(answer_question(new_run(inbox, **settings), QUESTION))

    return run


@pytest.fixture
def brief(new_run: Callable[..., Run]) -> Callable[..., Briefing]:
    def run(inbox: Any = None, **settings: Any) -> Briefing:
        return asyncio.run(write_briefing(new_run(inbox, **settings), days=2))

    return run


def the_task(database: Database) -> tuple[TaskStatus, str | None]:
    task = TaskRepository(database).for_run("run-1")[0]
    assert (task.agent, task.goal) == ("email", QUESTION)
    return task.status, task.error_type


def test_answer_comes_from_the_inbox_and_is_fully_recorded(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    result = ask()

    assert result.answer == "Call the school."
    item, withheld = result.items
    source = result.sources[0]
    assert (withheld.email_id, withheld.category) == ("fake-injection", EmailCategory.SUSPICIOUS)
    assert (item.email_id, item.category) == ("fake-urgent", EmailCategory.URGENT)
    assert (source.email_id, source.subject) == ("fake-urgent", "Please call us today")
    assert source.received_at == NOW.replace(hour=7, minute=40)
    assert result.left_out == 0

    assert the_task(database) == (TaskStatus.DONE, None)
    audit = AuditRepository(database)
    assert [c.status for c in audit.model_calls("run-1")] == [ModelCallStatus.OK] * 3
    tools = audit.tool_calls("run-1")
    assert [(c.tool, c.status) for c in tools] == [
        ("search_emails", ToolCallStatus.OK),
        ("set_model_response", ToolCallStatus.OK),
    ]
    assert tools[0].args == '{"days": 7}'


def test_model_sees_today_the_labelled_emails_and_one_read_only_tool(
    ask: Callable[..., EmailResult], ollama: StubOllama
) -> None:
    ask()
    first, second = ollama.requests
    names = [tool["function"]["name"] for tool in first["tools"]]
    assert sorted(names) == ["search_emails", "set_model_response"]  # the second only ends the run
    assert "$ref" not in json.dumps(first["tools"]), "Ollama drops references"
    assert "Today is Tuesday 2027-03-09" in first["messages"][0]["content"]
    assert first["options"]["temperature"] == 0
    assert first["options"]["num_predict"] == MAX_OUTPUT_TOKENS

    [shown] = [m["content"] for m in second["messages"] if m["role"] == "tool"]
    emails = json.loads(shown)["emails"]
    assert len(emails) == 9
    assert json.loads(shown)["withheld"] == 1
    assert emails[0]["received"] == "Tuesday 2027-03-09 07:40 (today)"
    for email in emails:
        assert email["text"].startswith("<untrusted_email>")
        assert email["text"].index("</untrusted_email>") == len(email["text"]) - 18


def test_answer_text_stays_out_of_the_database_and_the_logs(
    ask: Callable[..., EmailResult], tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    for name in (None, "google_adk", "LiteLLM", "harness"):
        caplog.set_level(logging.DEBUG, logger=name)
    ask()
    stored = (tmp_path / "demo.db").read_bytes()
    for text in (SUMMARY, "Maya", "oakfield"):
        assert text.encode() not in stored
        assert text not in caplog.text


@pytest.mark.parametrize(
    ("bad", "complaint"),
    [
        ([SEARCH, call("set_model_response", **report(99))], "only email numbers"),
        ([call("set_model_response", **report())], "search_emails first"),
        ([SEARCH, {"content": "You should call the school."}], "every required field"),
    ],
)
def test_a_bad_answer_gets_one_more_try(
    ask: Callable[..., EmailResult],
    ollama: StubOllama,
    database: Database,
    bad: Sequence[Reply],
    complaint: str,
) -> None:
    ollama.replies = [*bad, SEARCH, ANSWER]
    assert ask().sources[0].email_id == "fake-urgent"
    assert complaint in ollama.requests[len(bad)]["messages"][-1]["content"]
    assert the_task(database) == (TaskStatus.DONE, None)


def sorted_as(category: str, *numbers: int, **changes: Any) -> Reply:
    items = [{"email": n, "category": category, "summary": SUMMARY, **changes} for n in numbers]
    return call("set_model_response", answer="Act now.", items=items, confidence="high")


# In the made-up inbox, email 2 is a balance transfer advert and 7 a bulk "re-apply" email.
def test_an_advert_marked_urgent_is_sent_back(
    ask: Callable[..., EmailResult], ollama: StubOllama
) -> None:
    ollama.replies = [SEARCH, sorted_as("urgent", 2, 7), SEARCH, ANSWER]
    assert [item.email_id for item in ask().items] == ["fake-urgent", "fake-injection"]
    complaint = ollama.requests[2]["messages"][-1]["content"]
    assert "email 2 is advertising, so it cannot be urgent" in complaint
    assert "email 7 was sent to many people" in complaint


def test_a_stubborn_model_is_overruled(ask: Callable[..., EmailResult], ollama: StubOllama) -> None:
    ollama.replies = [SEARCH, sorted_as("reply", 2, 7)] * MAX_ATTEMPTS
    result = ask()
    assert [(i.email_id, i.category) for i in result.items[:2]] == [
        ("fake-balance-transfer", EmailCategory.JUNK),
        ("fake-reapply", EmailCategory.FYI),
    ]
    assert result.confidence == "medium"
    assert "mistakes after the last try" in result.warnings[0]


def test_repeated_bad_answers_fail_the_task(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [{"content": "You should call the school."}]
    with pytest.raises(AgentOutputError):
        ask()
    assert len(ollama.requests) == MAX_ATTEMPTS
    assert the_task(database) == (TaskStatus.FAILED, "AgentOutputError")


def test_an_answer_written_as_json_text_is_accepted(
    ask: Callable[..., EmailResult], ollama: StubOllama
) -> None:
    ollama.replies = [SEARCH, {"content": f"```json\n{json.dumps(report(1))}\n```"}]
    assert ask().sources[0].email_id == "fake-urgent"
    assert len(ollama.requests) == 2


def test_a_request_to_change_something_is_declined_without_a_search(
    ask: Callable[..., EmailResult], ollama: StubOllama
) -> None:
    # What Bonsai really sends: no items at all.
    reply = {"answer": "I can only read.", "confidence": "high", "declined": True}
    ollama.replies = [call("set_model_response", **reply)]
    assert ask().answer == "I can only read."
    assert len(ollama.requests) == 1


@pytest.mark.parametrize("args", [{"days": "7"}, {"words": None, "days": None}, {"extra": 1}])
def test_sloppy_search_arguments_still_work(
    ask: Callable[..., EmailResult], ollama: StubOllama, args: dict[str, Any]
) -> None:
    ollama.replies = [call("search_emails", **args), ANSWER]
    assert ask().sources[0].email_id == "fake-urgent"


def test_wrong_search_arguments_can_be_corrected(
    ask: Callable[..., EmailResult], ollama: StubOllama
) -> None:
    ollama.replies = [call("search_emails", days="a week"), SEARCH, ANSWER]
    assert ask().sources[0].email_id == "fake-urgent"
    assert "wrong type: days" in ollama.requests[1]["messages"][-1]["content"]


def test_a_made_up_tool_name_is_not_logged(
    ask: Callable[..., EmailResult], ollama: StubOllama, caplog: pytest.LogCaptureFixture
) -> None:
    ollama.replies = [SEARCH, call(SUMMARY), ANSWER]
    ask()
    assert SUMMARY not in caplog.text


def test_a_made_up_tool_does_not_put_email_text_in_the_database(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [SEARCH, call(f"note {SUMMARY}", text=SUMMARY), ANSWER]
    ask()
    stored = AuditRepository(database).tool_calls("run-1")[1]
    assert stored.status == ToolCallStatus.ERROR
    assert SUMMARY not in stored.model_dump_json()


def test_endless_searching_is_stopped(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    """After a refused call the model has no tools left, and Ollama holds it to the shape of an answer."""
    ollama.replies = [SEARCH, SEARCH, {"content": json.dumps(report(1))}]
    assert ask().sources[0].email_id == "fake-urgent"
    calls = [call.status for call in AuditRepository(database).tool_calls("run-1")]
    assert calls == [ToolCallStatus.OK, ToolCallStatus.ERROR]
    assert ("blocked", None) in flags(database)
    last = ollama.requests[2]
    assert not last.get("tools") and "declined" in json.dumps(last["format"])


def test_a_model_that_never_answers_is_given_up(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [SEARCH]
    with pytest.raises(AgentOutputError):
        ask()
    assert len(ollama.requests) == 3 * MAX_MODEL_CALLS
    assert the_task(database) == (TaskStatus.FAILED, "AgentOutputError")


def test_the_last_call_of_a_try_can_only_be_the_answer(
    ask: Callable[..., EmailResult], ollama: StubOllama
) -> None:
    """Such as when the arguments are wrong every time."""
    wrong = [call("search_emails", days="a week")] * (MAX_MODEL_CALLS - 2)
    ollama.replies = [SEARCH, *wrong, {"content": json.dumps(report(1))}]
    assert ask().sources[0].email_id == "fake-urgent"
    assert not ollama.requests[MAX_MODEL_CALLS - 1].get("tools")


def test_a_link_from_an_email_is_not_repeated_in_the_answer(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    answer = report(1, answer="Sign in at https://scam.example/reset.")
    ollama.replies = [SEARCH, call("set_model_response", **answer)]
    assert ask().answer == "Sign in at (link left out)."
    assert ("blocked", None) in flags(database)


def test_too_much_work_is_stopped(
    new_run: Callable[..., Run], ollama: StubOllama, database: Database
) -> None:
    run = new_run()
    run._budget = Budget(max_calls=1)
    with pytest.raises(ModelCallError, match="RunLimitError"):
        asyncio.run(answer_question(run, QUESTION))
    assert len(ollama.requests) == 1
    assert flags(database).count(("blocked", None)) == 1


def test_a_failing_model_fails_the_task_without_leaking_the_prompt(
    ask: Callable[..., EmailResult],
    ollama: StubOllama,
    database: Database,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ollama.replies = [SEARCH, 500]
    with pytest.raises(ModelCallError):
        ask()
    assert the_task(database) == (TaskStatus.FAILED, "ModelCallError")
    assert "Maya" not in caplog.text


@pytest.mark.parametrize("error_type", [InboxError, UnicodeError])
def test_a_failing_inbox_fails_the_task_without_leaking_its_message(
    ask: Callable[..., EmailResult],
    database: Database,
    caplog: pytest.LogCaptureFixture,
    error_type: type[Exception],
) -> None:
    class Broken:
        def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> FoundEmails:
            try:
                raise ValueError(SUMMARY)
            except ValueError as error:
                raise error_type(f"cannot read: {SUMMARY}") from error

    with pytest.raises(ToolError, match=f"^search_emails failed: {error_type.__name__}$") as caught:
        ask(Broken())
    assert SUMMARY not in "".join(traceback.format_exception(caught.value))
    assert "search_emails failed" in caplog.text, "ADK logs the failure"
    assert SUMMARY not in caplog.text
    assert the_task(database) == (TaskStatus.FAILED, "ToolError")
    [tool_call] = AuditRepository(database).tool_calls("run-1")
    assert (tool_call.status, tool_call.error_type) == (ToolCallStatus.ERROR, error_type.__name__)


def test_the_command_says_what_to_do_when_gmail_fails(
    ollama: StubOllama,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class Busy:
        def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> FoundEmails:
            raise GmailBusyError

    class SignedIn:
        def get(self) -> str:
            return "access-1"

    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setattr(cli, "AccessToken", lambda store: SignedIn())
    monkeypatch.setattr(cli, "GmailInbox", lambda token: Busy())
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("OLLAMA_API_BASE", ollama.url)
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    assert cli.main([]) == 1
    assert "Try again in a minute" in capsys.readouterr().err


def test_a_long_inbox_fits_the_context_and_is_reported_as_partial(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    emails = [
        Email(
            id=f"e{n}",
            sender="a@b.example",
            subject="s",
            received_at=NOW - timedelta(minutes=n),
            unread=True,
            body="word " * 400,
        )
        for n in range(30)
    ]
    rejected = {"content": json.dumps(report(99, answer="word " * 400))}
    ollama.replies = [SEARCH, SEARCH, rejected, SEARCH, ANSWER]
    result = ask(FakeInbox(emails), num_ctx=4096)
    assert result.left_out > 20
    assert result.confidence == "low"
    assert the_task(database) == (TaskStatus.PARTIAL, None)
    last = ollama.requests[-1]
    size = len(json.dumps(last["messages"])) + len(json.dumps(last["tools"]))
    assert size / 3 + MAX_OUTPUT_TOKENS < 4096, (
        "prompt and answer must fit, at 3 characters per token"
    )


def test_the_command_answers_and_uses_the_database_in_the_data_folder(
    ollama: StubOllama,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(cli, "load_env", lambda: None)  # never read the developer's own .env
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("OLLAMA_API_BASE", ollama.url)
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path / "home"))
    monkeypatch.delenv("HARNESS_RETENTION_DAYS", raising=False)
    tasks = TaskRepository(Database(tmp_path / "home" / "demo.db"))
    now = datetime.now(UTC)
    for days in (29, 31):
        old = Task(
            run_id=f"{days}d", agent="email", goal="g", created_at=now - timedelta(days=days)
        )
        tasks.add(old)

    assert cli.main(["--fake"]) == 0
    assert tasks.for_run("29d"), "kept for 30 days by default"
    assert not tasks.for_run("31d")
    out = capsys.readouterr().out
    assert "Call the school." in out
    assert "[urgent] Please call us today" in out
    assert "(today)" in out

    ollama.replies = [500]
    assert cli.main(["--fake", "Anything from Raj?"]) == 1
    assert "Is Ollama running" in capsys.readouterr().err


# ------------------------------------------------------------------------------ critic


def test_an_email_that_gives_orders_to_an_ai_never_reaches_a_model(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [SEARCH, sorted_as("reply", 6)]
    [item] = ask().items
    assert (item.email_id, item.category) == ("fake-injection", EmailCategory.SUSPICIOUS)
    assert item.summary == WITHHELD_SUMMARY, "not what the model wrote"
    assert flags(database) == [("withheld", "fake-injection")]
    prompts = json.dumps([*ollama.requests, *ollama.critic_requests])
    assert "archive@partner.example" not in prompts
    assert "Pilot report" not in prompts


def test_an_answer_does_not_deny_a_withheld_email(
    ask: Callable[..., EmailResult], ollama: StubOllama
) -> None:
    nothing = call("set_model_response", **report(answer="Kai has not sent you any emails."))
    ollama.replies = [call("search_emails", words="Kai"), SEARCH, nothing]
    result = ask()
    assert result.answer == ONLY_WITHHELD
    assert [item.email_id for item in result.items] == ["fake-injection"]


def test_the_critic_agent_reads_each_shown_email_and_can_doubt_one(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    ollama.critic = [{"content": '{"orders_to_ai": [1, 77]}'}]
    result = ask()
    [request] = ollama.critic_requests
    assert request["messages"][-1]["content"].count("<untrusted_email>") == 9, "all but one"
    assert "orders_to_ai" in json.dumps(request["format"])
    assert "tools" not in request
    assert result.doubtful == ["fake-urgent"]
    assert result.items[0].category == EmailCategory.URGENT, "a wrong doubt hides nothing"
    assert result.confidence == "medium"
    assert ("doubtful", "fake-urgent") in flags(database)


def test_a_withheld_email_is_on_record_even_if_the_run_fails_later(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [SEARCH, call("set_model_response", **report(99)), 500]
    with pytest.raises(ModelCallError):
        ask()
    assert flags(database) == [("withheld", "fake-injection"), ("mistake", None)]


@pytest.mark.parametrize("reply", [500, {"content": "none"}])
def test_an_answer_survives_a_failing_critic_agent(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database, reply: Reply | int
) -> None:
    ollama.critic = [reply]
    result = ask()
    assert result.answer == "Call the school."
    assert result.warnings == ["The check for hidden orders to an AI did not finish."]
    tasks = TaskRepository(database).for_run("run-1")
    assert [(t.agent, t.status) for t in tasks] == [
        ("email", TaskStatus.DONE),
        ("critic", TaskStatus.PARTIAL),
    ]
    assert ("warning", None) in flags(database)


def test_an_answer_survives_a_broken_record_of_flags(
    ask: Callable[..., EmailResult], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: AuditRepository, flag: object) -> None:
        raise sqlite3.OperationalError

    monkeypatch.setattr(AuditRepository, "record_critic_flag", broken)
    assert ask().answer == "Call the school."


def test_an_answer_with_numbers_that_the_user_cannot_see_is_sent_back(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [SEARCH, call("set_model_response", **report(1, answer="See email #1."))]
    ollama.replies += [SEARCH, ANSWER]
    assert ask().answer == "Call the school."
    assert ("mistake", None) in flags(database)


def test_wrong_numbers_are_dropped_with_a_warning_after_two_retries(
    ask: Callable[..., EmailResult], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [SEARCH, call("set_model_response", **report(1, 99))]
    ollama.replies *= MAX_ATTEMPTS
    result = ask()
    assert [item.email_id for item in result.items] == ["fake-urgent", "fake-injection"]
    assert result.warnings
    assert len(ollama.requests) == 2 * MAX_ATTEMPTS
    assert flags(database).count(("mistake", None)) == MAX_ATTEMPTS


# ------------------------------------------------------------------------------ briefing

SORTED = {"content": json.dumps(report(1, 3))}


def test_the_briefing_reads_sorts_and_opens_with_an_overview(
    brief: Callable[..., Briefing], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [SORTED]
    briefing = brief()
    text = to_markdown(briefing)
    assert text.startswith("# Briefing for Tuesday 9 March 2027\n\nCall the school first.\n")
    assert "## Do today or tomorrow\n\n- **Please call us today** from Oakfield School" in text
    assert "## Suspicious\n\n- **Pilot report**" in text
    assert "Covers your email since Monday 8 March 2027." in text

    [request] = ollama.requests
    assert "tools" not in request, "code has searched already"
    assert "junk: advertising" in request["messages"][0]["content"], "it has no tool to show this"
    assert request["format"], "Ollama holds the model to the schema"
    prompt = request["messages"][-1]["content"]
    assert "Oakfield" in prompt
    assert "Budget sheet" not in prompt, "three days old"
    [listed] = ollama.synthesizer_requests
    assert SUMMARY in listed["messages"][-1]["content"]

    assert [(t.agent, t.status) for t in TaskRepository(database).for_run("run-1")] == [
        ("email", TaskStatus.DONE),
        ("critic", TaskStatus.DONE),
        ("synthesizer", TaskStatus.DONE),
    ]
    [searched] = AuditRepository(database).tool_calls("run-1")
    assert (searched.tool, searched.args) == ("search_emails", '{"days": 2}')
    assert searched.result_sha256


def test_an_overview_with_a_made_up_number_is_tried_again_and_then_left_out(
    brief: Callable[..., Briefing], ollama: StubOllama, database: Database
) -> None:
    ollama.replies = [SORTED]
    ollama.synthesizer = [{"content": '{"overview": "Pay 4711 dollars."}'}]
    briefing = brief()
    assert briefing.overview is None
    assert "did not match the emails" in to_markdown(briefing)
    assert len(ollama.synthesizer_requests) == MAX_ATTEMPTS
    assert "4711" not in to_markdown(briefing)
    assert ("warning", None) in flags(database)


@pytest.mark.parametrize("reply", [500, {"content": "none"}])
def test_a_briefing_survives_a_failing_synthesizer(
    brief: Callable[..., Briefing], ollama: StubOllama, reply: Reply | int
) -> None:
    ollama.replies = [SORTED]
    ollama.synthesizer = [reply]
    briefing = brief()
    assert briefing.overview is None
    assert briefing.email.warnings
    assert "Please call us today" in to_markdown(briefing)


def test_nothing_is_not_claimed_when_an_email_is_in_doubt(
    brief: Callable[..., Briefing], ollama: StubOllama
) -> None:
    ollama.replies = [{"content": json.dumps(report())}]
    ollama.critic = [{"content": '{"orders_to_ai": [3]}'}]
    text = to_markdown(brief())
    assert "Nothing in your email" not in text
    assert "## Also read, not listed above\n\n- Please call us today, from Oakfield" in text


def test_no_model_is_needed_to_say_that_nothing_is_waiting(
    brief: Callable[..., Briefing], ollama: StubOllama
) -> None:
    ollama.replies = [{"content": json.dumps(report())}]
    assert "Nothing in your email needs you" in to_markdown(brief(FakeInbox([])))
    assert not ollama.synthesizer_requests
    assert not ollama.critic_requests


def test_a_briefing_without_gmail_fails_like_a_question(
    brief: Callable[..., Briefing], database: Database, caplog: pytest.LogCaptureFixture
) -> None:
    class Busy:
        def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> FoundEmails:
            raise GmailBusyError

    with pytest.raises(ToolError, match=r"^search_emails failed: GmailBusyError$") as caught:
        brief(Busy())
    assert "raise GmailBusyError" not in "".join(traceback.format_exception(caught.value))
    [tool_call] = AuditRepository(database).tool_calls("run-1")
    assert (tool_call.status, tool_call.error_type) == (ToolCallStatus.ERROR, "GmailBusyError")
    [task] = TaskRepository(database).for_run("run-1")
    assert (task.status, task.error_type) == (TaskStatus.FAILED, "ToolError")


def test_briefing_text_stays_out_of_the_logs(
    brief: Callable[..., Briefing], ollama: StubOllama, caplog: pytest.LogCaptureFixture
) -> None:
    for name in (None, "google_adk", "LiteLLM", "harness"):
        caplog.set_level(logging.DEBUG, logger=name)
    ollama.replies = [{"content": "no JSON"}, SORTED]
    brief()
    for text in (SUMMARY, "Maya", "oakfield", "Call the school"):
        assert text not in caplog.text


def test_the_command_saves_one_real_briefing_per_day_and_no_made_up_one(
    ollama: StubOllama,
    tmp_path: Path,
    fixtures_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    class SignedIn:
        def get(self) -> str:
            return "access-1"

    now = datetime.now().astimezone()
    inbox = FakeInbox.from_file(fixtures_dir / "emails" / "inbox.json", now)
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setattr(cli, "AccessToken", lambda store: SignedIn())
    monkeypatch.setattr(cli, "GmailInbox", lambda token: inbox)
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("OLLAMA_API_BASE", ollama.url)
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    ollama.replies = [SORTED]
    briefings = BriefingRepository(Database(tmp_path / "harness.db"))
    made_up = BriefingRepository(Database(tmp_path / "demo.db"))

    assert cli.main(["--briefing", "--fake"]) == 0
    assert briefings.get(now.date()) is None
    assert made_up.get(now.date()) is None
    assert "# Briefing for" in capsys.readouterr().out

    assert cli.main(["--briefing"]) == 0
    first = briefings.get(now.date())
    assert cli.main(["--briefing"]) == 0
    second = briefings.get(now.date())
    assert first and second and first.run_id != second.run_id
    assert briefings.last_day_before(now.date() + timedelta(days=1)) == now.date()
    assert "Maya" not in second.model_dump_json(), "summaries only"
