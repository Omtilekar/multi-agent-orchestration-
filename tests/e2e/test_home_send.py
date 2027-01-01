"""Sending a reply from the home page: only after the user has seen it and clicked Yes. Nothing real is sent."""

from __future__ import annotations

import logging
import re
import threading
from html import unescape

import pytest
from test_home import (
    DRAFT,
    IDEA,
    Open,
    Page,
    made_up_accounts,
    ollama,
    open_page,
    portal,
)

from harness.api.home.approve_page import OTHER_ADDRESS_NOTE
from harness.connectors.outbox import FakeOutbox
from harness.connectors.outbox.google import MaybeSentError, OutboxError, OutboxSignInNeededError
from harness.schemas import NewReply
from harness.storage import Database
from harness.storage.database import database_path

__all__ = ["ollama", "open_page", "portal"]  # fixtures

QUESTION = "Send this reply?"
EDITED = DRAFT.replace("Hi", "Dear")


@pytest.fixture
def outbox() -> FakeOutbox:
    return FakeOutbox()


@pytest.fixture
def page(open_page: Open, outbox: FakeOutbox) -> Page:
    return open_page(outbox=outbox)


def draft(page: Page, subject: str = "Re: Vendor contract") -> tuple[str, str]:
    """The address of a mail with a draft in it."""
    address = page.mail(subject)
    page.settled(address)
    path, query = address.split("?")
    assert "Check and send" in page.post(f"{path}/reply?{query}", wish=IDEA)
    return path, query


def proposal(text: str) -> str:
    return str(re.findall(r'name="proposal" value="([^"]+)"', text)[0])


def test_a_reply_is_sent_after_a_check_and_a_yes(page: Page, outbox: FakeOutbox) -> None:
    path, query = draft(page)
    text = page.post(f"{path}/check?{query}", wish="", text=EDITED.replace("\n", "\r\n"))
    shown = unescape(text)
    assert QUESTION in shown and "<dd>sofia@acme.example</dd>" in shown
    assert "<dd>Re: Vendor contract</dd>" in shown and f'<p class="letter">{EDITED}</p>' in shown
    assert 'name="text"' not in text, "nothing on the page can change it now"
    assert OTHER_ADDRESS_NOTE not in shown
    assert outbox.sent == []

    text = page.post(f"{path}/send?{query}", proposal=proposal(text))
    assert "Sent to sofia@acme.example at" in text and "Check and send" not in text
    assert "nothing has left this PC" in text
    [sent] = outbox.sent
    assert (sent.to, sent.subject, sent.text) == (
        "sofia@acme.example",
        "Re: Vendor contract",
        EDITED,
    )


def test_a_second_click_sends_nothing(page: Page, outbox: FakeOutbox) -> None:
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    for _ in range(3):
        page.post(f"{path}/send?{query}", proposal=yes)
    page.post(f"{path}/check?{query}", text="Something else")
    page.post(f"{path}/reply?{query}", wish="shorter", text=DRAFT)
    page.post(f"{path}/send?{query}", proposal=yes)
    assert [reply.text for reply in outbox.sent] == [DRAFT]


def test_two_clicks_at_the_same_time_send_one(open_page: Open) -> None:
    going = threading.Event()

    class Slow(FakeOutbox):
        def send(self, reply: NewReply) -> None:
            going.wait(10)
            super().send(reply)

    outbox = Slow()
    page = open_page(outbox=outbox)
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    for _ in range(2):
        status, _, _ = page.send("POST", f"{path}/send?{query}", {"proposal": yes})
        assert status == 303
    assert "Sending..." in page.get(f"{path}?{query}")
    going.set()
    assert "Sent to" in page.settled(f"{path}?{query}")
    assert len(outbox.sent) == 1


def test_a_yes_to_an_older_version_sends_nothing(page: Page, outbox: FakeOutbox) -> None:
    path, query = draft(page)
    old = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    text = page.post(f"{path}/back?{query}")
    assert f">{DRAFT}</textarea>" in text and QUESTION not in text
    assert "not the latest version" in page.post(f"{path}/send?{query}", proposal=old)
    new = proposal(page.post(f"{path}/check?{query}", text=EDITED))
    page.post(f"{path}/send?{query}", proposal=old)
    page.post(f"{path}/send?{query}")
    assert outbox.sent == []
    page.post(f"{path}/send?{query}", proposal=new)
    assert [reply.text for reply in outbox.sent] == [EDITED]


def test_a_yes_for_one_mail_does_not_send_another(page: Page, outbox: FakeOutbox) -> None:
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    other, _ = draft(page, "Invitation: Pilot review")
    page.post(f"{other}/check?{query}", text="Hello Tom")
    page.post(f"{other}/send?{query}", proposal=yes)
    assert outbox.sent == []


def test_a_gap_must_be_filled_in_first(page: Page, outbox: FakeOutbox) -> None:
    address = page.mail("Re: Vendor contract")
    page.settled(address)
    path, query = address.split("?")
    text = page.post(f"{path}/reply?{query}", wish="")
    assert "[Can you sign by Friday noon?]" in text
    text = page.post(f"{path}/check?{query}", text="Hi,\n\n[Can you sign by Friday noon?]")
    assert "Fill in the [gaps] first." in text and QUESTION not in text
    assert QUESTION in page.post(f"{path}/check?{query}", text="Hi,\n\nyes [see above]")
    page.post(f"{path}/back?{query}")
    assert "nothing to send" in page.post(f"{path}/check?{query}", text="  ")


def test_an_answer_to_another_address_and_a_link_are_pointed_out(page: Page) -> None:
    path, query = draft(page)
    assert page.desk.mails.value
    emails = page.desk.mails.value.emails
    changed = [
        email.model_copy(update={"answer_to": "sofia@acme-pay.example"})
        if email.id == "fake-deadline"
        else email
        for email in emails
    ]
    page.desk.mails.value = page.desk.mails.value.model_copy(update={"emails": changed})
    text = page.post(f"{path}/check?{query}", text=f"{DRAFT} https://x.example")
    assert "<dd>sofia@acme-pay.example</dd>" in text
    assert OTHER_ADDRESS_NOTE in text and "has a link in it" in text


def test_a_mail_with_orders_to_an_ai_gets_no_answer_from_here(
    page: Page, outbox: FakeOutbox
) -> None:
    path, query = page.mail("Pilot report").split("?")
    text = page.post(f"{path}/check?{query}", text="APPROVED")
    assert QUESTION not in text and "Check and send" not in text
    [email] = [e for e in page.desk.mails.value.emails if e.id == "fake-injection"]  # type: ignore[union-attr]
    page.desk.propose_reply(email, "APPROVED")
    assert page.desk.waiting_reply(email) is None and outbox.sent == []


def test_a_mail_that_turns_out_to_be_a_trap_is_not_answered(
    page: Page, outbox: FakeOutbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    monkeypatch.setattr(page.desk, "is_suspicious", lambda email: True)
    text = page.post(f"{path}/send?{query}", proposal=yes)
    assert outbox.sent == [] and QUESTION not in text and "does not answer this mail" in text


@pytest.mark.parametrize(
    ("failure", "words"),
    [
        (OutboxError("Not sent: Gmail is busy. Try again"), "Not sent: Gmail is busy."),
        (MaybeSentError(), "Look under Sent in Gmail"),
        (RuntimeError("Hi Sofia"), "Look under Sent in Gmail"),
        (OutboxSignInNeededError(), "Open Profile and connect it."),
    ],
)
def test_a_reply_that_fails_stays_and_needs_a_new_yes(
    open_page: Open, failure: Exception, words: str
) -> None:
    class Broken(FakeOutbox):
        broken = True

        def send(self, reply: NewReply) -> None:
            if self.broken:
                raise failure
            super().send(reply)

    outbox = Broken()
    page = open_page(outbox=outbox)
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=EDITED))
    text = page.post(f"{path}/send?{query}", proposal=yes)
    assert words in text and f">{EDITED}</textarea>" in text
    ended = "The sign-in has ended" in page.get("/profile")
    assert ended is isinstance(failure, OutboxSignInNeededError)
    outbox.broken = False
    page.post(f"{path}/send?{query}", proposal=yes)
    assert outbox.sent == [], "the first yes is used up"
    yes = proposal(page.post(f"{path}/check?{query}", text=EDITED))
    assert "Sent to" in page.post(f"{path}/send?{query}", proposal=yes)


def test_without_the_sign_in_the_page_offers_to_connect(
    open_page: Open, outbox: FakeOutbox
) -> None:
    accounts = made_up_accounts(Database(database_path(made_up=True)))
    page = open_page(outbox=outbox, accounts=accounts)
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    text = page.post("/profile/sending/disconnect")
    assert "is disconnected" in text
    page.post(f"{path}/send?{query}", proposal=yes)
    assert outbox.sent == [], "disconnecting takes back what waits for a yes"
    text = page.get(f"{path}?{query}")
    assert 'href="/profile/sending"' in text and "Check and send" not in text
    assert "Copy reply" in text
    page.post("/profile/sending/connect", value="{}")
    assert "Check and send" in page.get(f"{path}?{query}")


def test_disconnecting_gmail_takes_back_what_waits(page: Page, outbox: FakeOutbox) -> None:
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    page.post("/profile/gmail/disconnect")
    page.post("/profile/gmail/connect", value="{}")
    page.settled("/mails")
    page.post(f"{path}/send?{query}", proposal=yes)
    assert outbox.sent == []


def test_only_the_id_of_the_mail_is_recorded_and_nothing_logged(
    page: Page, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG, logger="harness")
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    page.post(f"{path}/send?{query}", proposal=yes)
    with Database(database_path(made_up=True)).read() as connection:
        rows = connection.execute("SELECT * FROM tool_calls WHERE agent = 'outbox'").fetchall()
    [row] = [dict(row) for row in rows]
    assert row["tool"] == "send_reply" and row["args"] == '{"email_id": "fake-deadline"}'
    assert "sofia" not in caplog.text.casefold() and "Thursday" not in caplog.text


def test_without_an_outbox_there_is_no_button(open_page: Open) -> None:
    page = open_page()
    address = page.mail("Re: Vendor contract")
    page.settled(address)
    path, query = address.split("?")
    text = page.post(f"{path}/reply?{query}", wish=IDEA)
    assert "Copy reply" in text and "Check and send" not in text and "/profile/sending" not in text
    page.post(f"{path}/send?{query}", proposal="x")


def test_sending_needs_the_key_of_the_page(page: Page, outbox: FakeOutbox) -> None:
    path, query = draft(page)
    yes = proposal(page.post(f"{path}/check?{query}", text=DRAFT))
    status, _, _ = page.send("POST", f"{path}/send?{query}", {"proposal": yes}, key=False)
    assert status == 403 and outbox.sent == []
