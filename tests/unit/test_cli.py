"""The `harness` command: input checks and what it prints. Whole runs are in tests/e2e."""

from __future__ import annotations

import logging
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import pytest

from harness import cli
from harness.schemas import (
    Confidence,
    Email,
    EmailCategory,
    EmailItem,
    EmailResult,
    EmailSource,
    FoundEmails,
)

NOW = datetime(2027, 3, 9, 9, 30, tzinfo=UTC)


def result(**changes: object) -> EmailResult:
    item = EmailItem(
        email_id="a", category=EmailCategory.REPLY, summary="Sign it.", deadline="by Friday noon"
    )
    source = EmailSource(email_id="a", sender="s@x.example", subject="Contract", received_at=NOW)
    values = {"answer": "Sign.", "items": [item], "sources": [source], "left_out": 0}
    return EmailResult.model_validate({**values, "confidence": Confidence.HIGH, **changes})


def test_render_shows_source_and_quoted_deadline() -> None:
    text = cli.render(result(), NOW)
    assert "[reply] Contract" in text
    assert "s@x.example, Tuesday 2027-03-09 09:30 (today)" in text
    assert 'Deadline in the email: "by Friday noon"' in text
    assert "Not read" not in text


def test_render_says_what_was_not_read() -> None:
    assert "Not read: 3 more matching emails." in cli.render(result(left_out=3), NOW)
    text = cli.render(result(left_out=3, adverts_left_out=70), NOW)
    assert "Not read: 3 more matching emails and 70 adverts." in text


def test_junk_is_only_named_next_to_other_mail() -> None:
    items = [
        EmailItem(email_id="a", category=EmailCategory.REPLY, summary="Sign it."),
        EmailItem(email_id="b", category=EmailCategory.JUNK, summary="Claim it."),
    ]
    sources = [
        EmailSource(email_id=name, sender="s", subject=f"About {name}", received_at=NOW)
        for name in "ab"
    ]
    text = cli.render(result(items=items, sources=sources), NOW)
    assert "Sorted as junk: About b" in text
    assert "Claim it." not in text
    assert "[junk]" in cli.render(result(items=items[1:], sources=sources), NOW)


def test_control_characters_are_not_printed(capsys: pytest.CaptureFixture[str]) -> None:
    cli._print("safe\x1b[2J\u202e\nnext")
    assert capsys.readouterr().out == "safe [2J \nnext\n"


@pytest.mark.parametrize("question", [" ", "x" * 1001])
def test_bad_question_is_refused(question: str) -> None:
    with pytest.raises(SystemExit):
        cli.main([question])


def test_missing_model_is_explained(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.delenv("HARNESS_MODEL", raising=False)
    assert cli.main([]) == 1
    assert "HARNESS_MODEL is not set" in capsys.readouterr().err


def test_a_source_is_required_for_every_item() -> None:
    with pytest.raises(ValueError, match="no source"):
        result(sources=[])


def test_an_email_cannot_fake_another_entry() -> None:
    fake = EmailSource(
        email_id="a", sender="x\n\n[urgent] Bank", subject="Hi\n[urgent] Pay", received_at=NOW
    )
    starts = [
        line for line in cli.render(result(sources=[fake]), NOW).splitlines() if "[" in line[:1]
    ]
    assert starts == ["[reply] Hi [urgent] Pay"]


def test_adk_is_silent_only_while_the_command_runs(capsys: pytest.CaptureFixture[str]) -> None:
    child = logging.getLogger("google_adk.google.adk.models.lite_llm")
    with cli._quiet_adk():
        child.error("hidden")
    assert logging.getLogger("google_adk").propagate
    assert "hidden" not in capsys.readouterr().err


def test_an_unusable_data_folder_is_explained(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "file").write_text("")
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path / "file"))
    assert cli.main(["--fake"]) == 1
    assert "Cannot use the database" in capsys.readouterr().err


def test_real_gmail_is_the_default_and_a_missing_sign_in_is_explained(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    class SignedOut:
        def load(self) -> None:
            return None

    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setattr(cli, "WindowsSignInStore", SignedOut)
    monkeypatch.setenv("HARNESS_MODEL", "ollama_chat/fake")
    monkeypatch.setenv("HARNESS_DATA_DIR", str(tmp_path))
    deleted: list[int] = []
    monkeypatch.setattr(cli, "delete_old_records", lambda database, days: deleted.append(days))
    assert cli.main([]) == 1
    assert "uv run harness --login" in capsys.readouterr().err
    assert deleted, "old records are deleted at every start, also without a sign-in"


def test_login_explains_a_missing_client_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setenv("HARNESS_SECRETS_DIR", str(tmp_path))
    assert cli.main(["--login"]) == 1
    assert "docs/gmail-setup.md" in capsys.readouterr().err


def test_check_shows_counts_but_no_email_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Inbox:
        def __init__(self) -> None:
            self.problems = Counter({"email, id: missing": 1})

        def search(self, words: list[str], since: datetime, unread_only: bool) -> FoundEmails:
            private = Email(
                id="a", sender="Raj", subject="Raj", received_at=NOW, unread=True, body="Raj"
            )
            return FoundEmails(emails=[] if words else [private], not_loaded=["b"])

    monkeypatch.setattr(cli, "GmailInbox", lambda token: Inbox())
    assert cli.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "1 emails read (0 without text), 1 not read" in out
    assert "Unreadable: 1 x email, id: missing" in out
    assert "Gmail works." in out
    assert "Raj" not in out
