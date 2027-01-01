"""The Talk page of `harness --home`, over HTTP with a stub Ollama, a fake microphone and made-up mail."""

from __future__ import annotations

import logging
import sys
import time
from array import array
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from threading import Event

import pytest
from test_home import Open, Page, ollama, open_page, portal

from harness import cli
from harness.agents.run import Run
from harness.api.home import talker as talker_module
from harness.connectors.gmail.fake import FakeInbox
from harness.schemas import Briefing, Card
from harness.schemas.voice import Spoken
from harness.storage import BriefingRepository
from harness.voice import Sound, VoiceKit, VoiceModels

__all__ = ["ollama", "open_page", "portal"]  # the fixtures


class Ear:
    started = finished = True

    def listen(self, block: array[float]) -> None: ...


class Speech:
    """Hears `text`, whatever was said."""

    def __init__(self) -> None:
        self.text = "What needs my attention?"
        self.said: list[str] = []
        self.released = 0

    def new_ear(self) -> Ear:
        return Ear()

    def prepare(self) -> None: ...

    def hear(self, samples: array[float]) -> str:
        return self.text

    def say(self, text: str) -> Sound:
        self.said.append(text)
        return Sound(array("f", [1.0]), 100)

    def release(self) -> None:
        self.released += 1


class Room:
    def __init__(self) -> None:
        self.recordings = 0
        self.go_on = Event()
        self.go_on.set()

    def microphone(self) -> Iterator[array[float]]:
        self.recordings += 1
        yield array("f", [0.5])

    def play(self, samples: array[float], rate: int, stop: Event) -> None:
        while not (self.go_on.is_set() or stop.is_set()):
            time.sleep(0.01)


@pytest.fixture
def speech() -> Speech:
    return Speech()


@pytest.fixture
def room() -> Room:
    return Room()


def _briefings() -> BriefingRepository:
    ready = cli._prepare(fake=True)
    assert ready
    return BriefingRepository(ready[1])


@pytest.fixture
def kit(speech: Speech, room: Room, tmp_path: Path) -> VoiceKit:
    return VoiceKit(VoiceModels(tmp_path / "voice", ()), speech, room.microphone, room.play)


@pytest.fixture
def page(open_page: Open, kit: VoiceKit) -> Page:
    briefings = _briefings()
    return open_page(
        voice=kit,
        write_briefing=lambda run: cli._make_briefing(run, briefings, save=False)[0],
    )


def test_a_question_is_heard_and_its_answer_read_aloud(
    page: Page,
    speech: Speech,
    room: Room,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def answer(run: Run, question: str, *_: object) -> Spoken:
        assert question == "What needs my attention?"
        return Spoken(lines=["Two emails need you.", "Sofia Marin: sign."], sources=["Contract"])

    monkeypatch.setattr(talker_module, "answer_aloud", answer)  # test_voice_command has the agents
    caplog.set_level(logging.DEBUG)
    page.settled("/")
    text = page.post("/talk/listen")
    assert "What needs my attention?" in text and "Read it again" in text
    assert room.recordings == 1 and speech.said and speech.released
    talker = page.desk.talker
    assert talker and talker.talk and talker.talk.said
    assert speech.said == ["Two emails need you.", "Sofia Marin: sign."]
    ours = [r.getMessage() for r in caplog.records if r.name.startswith("harness")]
    assert "attention" not in " ".join(ours) and "Sofia" not in " ".join(ours)

    speech.said.clear()
    page.post("/talk/again")
    assert speech.said and room.recordings == 1


@pytest.mark.parametrize(
    ("day", "says"),
    [
        (4, "One email needs you today or tomorrow. Oakfield School: Needs an answer."),
        (8, "2 emails need you today or tomorrow. Oakfield School: Needs an answer."),
    ],
    ids=["Monday", "Friday, when the contract is due"],
)
def test_a_briefing_is_read(
    open_page: Open, kit: VoiceKit, speech: Speech, day: int, says: str
) -> None:
    now = datetime(2027, 1, day, 9, tzinfo=UTC)

    def write(run: Run) -> Briefing:
        run = replace(run, now=now, inbox=FakeInbox.from_file(cli.FAKE_INBOX, now))
        return cli._make_briefing(run, _briefings(), save=False)[0]

    page = open_page(voice=kit, write_briefing=write)
    page.settled("/")
    page.post("/talk/briefing")
    assert speech.said[0] == f"Your briefing for {now:%A}, January {day}."
    said = " ".join(speech.said)
    assert says in said
    assert "Sofia Marin: Needs an answer. Deadline: by Friday noon." in said
    assert "Be careful. One email looks suspicious: from Kai Lund." in said


def test_what_was_misheard_can_be_typed(page: Page, room: Room) -> None:
    page.settled("/")
    text = page.post("/talk", question="Give me  my briefing")
    assert "Give me my briefing" in text and room.recordings == 0


def test_stop_ends_the_reading_but_keeps_the_answer(page: Page, speech: Speech, room: Room) -> None:
    page.settled("/")
    room.go_on.clear()
    page.send("POST", "/talk/briefing", {})
    talker = page.desk.talker
    assert talker
    deadline = time.monotonic() + 30
    while not (talker.talk and talker.talk.said):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert "Reading the answer aloud" in page.get("/talk")
    text = page.post("/talk/stop")
    assert "Your briefing for" in text and "Read it again" in text
    assert len(speech.said) < 5


def test_a_disconnected_account_takes_its_answer_along(page: Page) -> None:
    page.settled("/")
    page.post("/talk/briefing")
    page.desk.disconnect(Card.MAILS)
    assert "Your briefing for" not in page.get("/talk")


def test_nothing_is_recorded_before_voice_is_on(open_page: Open, tmp_path: Path) -> None:
    speech, room = Speech(), Room()
    models = VoiceModels(tmp_path / "voice")  # the real list of files, and none is there
    page = open_page(
        voice=VoiceKit(models, speech, room.microphone, room.play),
        write_briefing=lambda run: pytest.fail("not asked"),
    )
    text = page.get("/talk")
    assert "Switch voice on" in text and "Ask by voice" not in text
    page.post("/talk/listen")
    page.post("/talk", question="What needs my attention?")
    assert room.recordings == 0 and page.desk.talker and page.desk.talker.talk is None


def test_a_pc_without_sound_has_no_such_page(open_page: Open) -> None:
    page = open_page()
    assert 'href="/talk"' not in page.get("/")
    if sys.platform != "win32":
        assert cli._voice_kit() is None
