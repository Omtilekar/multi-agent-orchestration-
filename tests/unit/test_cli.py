"""The `harness` command: input checks and what it prints. Whole runs are in tests/e2e."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from harness import cli
from harness.schemas import Confidence, EmailCategory, EmailItem, EmailResult, EmailSource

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
    assert "3 more matching emails" in cli.render(result(left_out=3), NOW)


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
