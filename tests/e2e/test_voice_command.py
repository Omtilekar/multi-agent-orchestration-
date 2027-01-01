"""`harness --voice` and the spoken answers, with a stub Ollama, a fake microphone and made-up data."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from test_home_talk import Room, Speech
from test_planner import StubOllama, ollama, plan

from harness import cli
from harness.agents.aloud import NO_AGENT, NO_NOTES, NO_REPLY, wants_briefing
from harness.voice import VoiceKit, VoiceModels

__all__ = ["ollama"]  # the fixture


@pytest.fixture
def speech(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Speech:
    speech, room = Speech(), Room()
    kit = VoiceKit(VoiceModels(tmp_path, ()), speech, room.microphone, room.play)
    monkeypatch.setattr(cli, "_voice_kit", lambda: kit)
    return speech


def ask(monkeypatch: pytest.MonkeyPatch, *typed: str) -> None:
    """An empty line is a question by voice."""
    lines: Iterator[str] = iter([*typed, "/quit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))
    assert cli.main(["--fake", "--voice"]) == 0


def test_an_answer_of_two_agents_is_spoken(
    ollama: StubOllama, speech: Speech, monkeypatch: pytest.MonkeyPatch
) -> None:
    speech.text = "What does the school want, and is there news about Quillmind?"
    ask(monkeypatch, "")
    said = " ".join(speech.said)
    assert said.index("From your email:") < said.index("Call the school.") < said.index("From the")
    assert "Quillmind released Quill-4B." in said and "Other headlines:" in said
    assert not re.search(r"https?:|[*_#\[\]]", said)


def test_the_usual_question_needs_no_planner(
    ollama: StubOllama, speech: Speech, monkeypatch: pytest.MonkeyPatch
) -> None:
    ask(monkeypatch, "What needs my attention today?")
    assert "Call the school." in speech.said


def test_what_the_voice_cannot_do_is_said(
    ollama: StubOllama, speech: Speech, monkeypatch: pytest.MonkeyPatch
) -> None:
    ollama.replies["planner"] = [plan(("other", "What is the weather?"))]
    typed = ["Reply to Sofia", "Remember that I work from home on Fridays", "What is the weather?"]
    ask(monkeypatch, *typed)
    said = " ".join(speech.said)
    assert all(text in said for text in (NO_REPLY, NO_NOTES, NO_AGENT))


def test_a_failing_agent_does_not_end_the_talk(
    ollama: StubOllama,
    speech: Speech,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    ollama.replies["email"] = ["no JSON"]
    ask(monkeypatch, "What needs my attention?", "Reply to Sofia")
    assert "The email agent gave up" in capsys.readouterr().err
    assert " ".join(speech.said) == NO_REPLY


@pytest.mark.parametrize(
    ("question", "wanted"),
    [
        ("Give me my morning briefing.", True),
        ("Read me today's briefing", True),
        ("Read me today\u2019s briefing!", True),
        ("Brief me", True),
        ("Briefing, please.", True),
        ("Did Sofia send the briefing document?", False),
        ("What was said in the briefing room channel?", False),
        ("Who wrote about the briefing on Monday?", False),
    ],
)
def test_who_wants_a_briefing(question: str, wanted: bool) -> None:
    assert wants_briefing(question) is wanted
