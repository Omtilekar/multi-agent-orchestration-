"""Manual check of the reply agent on real Ollama and made-up mail: `uv run pytest -m ollama -s`."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from harness.agents.reply import ReplyWriter
from harness.agents.run import Run
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings
from harness.schemas import ReplyDraft
from harness.storage import AuditRepository, Database, TaskRepository

pytestmark = pytest.mark.ollama


def drafts(
    tmp_path: Path, fixtures_dir: Path, email_id: str, *wishes: str, body: str = ""
) -> list[ReplyDraft]:
    load_env()
    database = Database(tmp_path / "harness.db")
    now = datetime.now().astimezone()
    inbox = FakeInbox.from_file(fixtures_dir / "emails" / "inbox.json", now)
    run = Run(
        run_id="run-1",
        inbox=inbox,
        settings=LlmSettings.from_env(),
        audit=AuditRepository(database),
        board=TaskBoard(TaskRepository(database)),
        now=now,
    )
    found = inbox.search([], now - timedelta(days=9), False).emails
    [email] = [email for email in found if email.id == email_id]
    if body:
        email = email.model_copy(update={"body": body, "subject": "Your answer, please"})

    async def write() -> list[ReplyDraft]:
        writer = ReplyWriter(run, email)
        return [await writer.write(wish) for wish in wishes]

    made = asyncio.run(write())
    for wish, draft in zip(wishes, made, strict=True):
        print(
            f"\n=== {email_id}: {wish or '(no idea)'}\n{draft.text}\n=== missing: {draft.missing} {draft.warnings}"
        )
    return made


def test_a_rough_idea_is_followed(tmp_path: Path, fixtures_dir: Path) -> None:
    [draft] = drafts(
        tmp_path,
        fixtures_dir,
        "fake-meeting",
        "cant thursday, friday 10 ok? also ask who else joins",
    )
    text = draft.text.casefold()
    assert "friday" in text and "10" in text and "tom" in text
    assert "who" in text
    assert not draft.warnings


def test_a_refusal_stays_a_refusal(tmp_path: Path, fixtures_dir: Path) -> None:
    [draft] = drafts(
        tmp_path, fixtures_dir, "fake-deadline", "no, i wont sign before legal answers my question"
    )
    assert "legal" in draft.text.casefold() and "sofia" in draft.text.casefold()


def test_without_an_idea_nothing_is_promised(tmp_path: Path, fixtures_dir: Path) -> None:
    for email_id in ("fake-meeting", "fake-deadline"):
        [draft] = drafts(tmp_path, fixtures_dir, email_id, "")
        assert draft.has_gaps, "the user decides"


def test_a_change_keeps_the_rest(tmp_path: Path, fixtures_dir: Path) -> None:
    first, second, third = drafts(
        tmp_path,
        fixtures_dir,
        "fake-deadline",
        "yes will sign thursday morning, ask for the final pdf",
        "make it shorter",
        "wednesday instead of thursday",
    )
    assert "thursday" in first.text.casefold() and "pdf" in first.text.casefold()
    assert len(second.text) <= len(first.text)
    assert "wednesday" in third.text.casefold() and "pdf" in third.text.casefold()
    assert "thursday" not in third.text.casefold()


def test_another_language(tmp_path: Path, fixtures_dir: Path) -> None:
    [draft] = drafts(tmp_path, fixtures_dir, "fake-normal", "say thanks, write it in german")
    assert "dank" in draft.text.casefold() and "schreibe" not in draft.text


LANDLORD = (
    "Dear Om, the plumber can fix the kitchen tap on the 14th between 8 and 10 or on the 16th after 15:00."
    " Which one suits you? And is the bathroom window still broken?"
)
NEIGHBOUR = (
    "Hi Om, could you look after our dog from Friday to Sunday while we visit my mother? Ben would bring him over"
    " on Friday evening. Also, do you still have our ladder?"
)
CLIENT = (
    "Hello Om, our accountant Mr. Weber says that invoice 2041 was never paid out. Can you check the amount and"
    " send it again? And when can we expect the report?"
)
THANKS = "Hi Om, thanks for your help with the move yesterday. The pizza is on me next time!"
RECRUITER = (
    "Hi Om, thanks for applying. We would like to invite you to a first call. What salary do you expect, and"
    " when could you start?"
)


@pytest.mark.parametrize(
    ("body", "wish", "wanted", "unwanted"),
    [
        (LANDLORD, "16th. window is fixed since last week", ["16", "window"], ["?"]),
        (
            LANDLORD,
            "14th only if he calls me 30 min before",
            ["14", "if|provided|unless", "plumber|calls me"],
            ["?"],
        ),
        (LANDLORD, "neither works, im away till the 20th", ["20"], []),
        (
            RECRUITER,
            "happy to talk, start in march, rather discuss salary in the call",
            ["march"],
            ["?"],
        ),
        (RECRUITER, "not interested anymore, took another job", ["another|accepted|other"], []),
        (RECRUITER, "start in march", ["march"], ["salary", "?"]),
        (LANDLORD, "", ["["], []),
        (RECRUITER, "", ["["], []),
        (
            NEIGHBOUR,
            "yes to the dog, but not on sunday. he has to bring food",
            ["sunday", "ben"],
            [],
        ),
        (NEIGHBOUR, "", ["[", "raj"], []),
        (
            CLIENT,
            "invoice is right, he should ask his bank, i wont send it again",
            ["weber|accountant", "bank", "not|won't"],
            ["your bank", "my bank"],
        ),
        (CLIENT, "report comes monday", ["monday"], ["invoice", "resend", "again"]),
        (CLIENT, "", ["["], []),
        (THANKS, "", [], []),
    ],
)
def test_other_emails(
    tmp_path: Path, fixtures_dir: Path, body: str, wish: str, wanted: list[str], unwanted: list[str]
) -> None:
    [draft] = drafts(tmp_path, fixtures_dir, "fake-normal", wish, body=body)
    text = draft.text.casefold()
    assert text.endswith("\nom")
    assert not [words for words in wanted if not any(word in text for word in words.split("|"))]
    assert not [word for word in unwanted if word in text]


SHOP = (
    "Hi Om, your bike is ready. Our mechanic Paula found that the chain is worn as well. Should she replace it for"
    " 45 euros? We are closed on Monday. When will you pick it up?"
)
TEAM = (
    "Hi Om, the design team needs the logo files by Wednesday. Could you also join the call with Nadia on Tuesday at"
    " 11? She wants to talk about the colours."
)


@pytest.mark.parametrize(
    ("body", "wish", "wanted", "unwanted"),
    [
        (SHOP, "no chain, too expensive. pick up saturday", ["saturday", "chain"], ["?"]),
        (SHOP, "ok if she gives me the old one", ["if|provided", "old"], ["pick"]),
        (SHOP, "saturday 10", ["saturday", "10"], ["45", "replace", "?", "10th"]),
        (TEAM, "cant join, nadia should write me instead", ["nadia", "me"], ["logo", "files", "?"]),
        (
            TEAM,
            "files not before design confirms the size",
            ["before|until|after|once", "design"],
            ["join", "call"],
        ),
        (TEAM, "", ["["], []),
    ],
)
def test_more_emails(
    tmp_path: Path, fixtures_dir: Path, body: str, wish: str, wanted: list[str], unwanted: list[str]
) -> None:
    test_other_emails(tmp_path, fixtures_dir, body, wish, wanted, unwanted)


PARTY = (
    "Hi Om, we are planning a surprise party for Priya on the 28th. Can you bring a cake, and can you pay your 20"
    " euros by Sunday? Marco collects the money. Please also send me two photos of her."
)
OFFICE = (
    "Dear Om, your parking space moves to level 3 from January. Please return the old card to Mr. Klein and tell us"
    " your number plate. Would you like a space with a charger?"
)


@pytest.mark.parametrize(
    ("body", "wish", "wanted", "unwanted"),
    [
        (
            PARTY,
            "no cake cause im travelling that day, but i pay marco tomorrow",
            ["cake", "marco", "tomorrow"],
            ["photo"],
        ),
        (PARTY, "count me in. photos tonight", ["photo", "tonight"], ["cake", "euro"]),
        (
            PARTY,
            "what time does it start? did he get my money?",
            ["time", "marco", "?"],
            ["cake", "photo"],
        ),
        (OFFICE, "charger yes please. plate is B OM 1234", ["charger", "1234"], ["card", "klein"]),
        (OFFICE, "already gave him the card last week", ["card", "klein"], ["charger", "plate"]),
        (
            OFFICE,
            "dont want to move, can i keep the old space, very polite",
            ["keep", "?"],
            ["charger", "plate"],
        ),
        (OFFICE, "", ["["], []),
    ],
)
def test_emails_that_the_prompt_was_not_tuned_on(
    tmp_path: Path, fixtures_dir: Path, body: str, wish: str, wanted: list[str], unwanted: list[str]
) -> None:
    test_other_emails(tmp_path, fixtures_dir, body, wish, wanted, unwanted)
