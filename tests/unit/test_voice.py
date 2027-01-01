"""Listening and speaking without a microphone, speakers or models."""

from __future__ import annotations

import hashlib
import io
import time
from array import array
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Event
from typing import BinaryIO

import pytest

from harness.agents.aloud import MAX_LINE_CHARS, _sentence, _speakable
from harness.voice import (
    NothingHeardError,
    Sound,
    VoiceError,
    VoiceKit,
    VoiceModels,
    hear_question,
    read_aloud,
)
from harness.voice.models import FILES, ModelFile
from harness.voice.sound import to_bytes, to_floats
from harness.voice.talk import MAX_PIECE_CHARS, MAX_QUESTION_S, WAIT_FOR_SPEECH_S, pieces

QUIET, LOUD = array("f", [0.001] * 10), array("f", [0.5] * 10)


class FakeEar:
    """Takes anything loud as speech, and two quiet blocks after it as the end."""

    def __init__(self) -> None:
        self.started = self.finished = False
        self._quiet = 0

    def listen(self, block: array[float]) -> None:
        loud = max(block) > 0.1
        self.started = self.started or loud
        self._quiet = 0 if loud else self._quiet + 1
        self.finished = self.started and self._quiet >= 2


class FakeSpeech:
    def __init__(self, text: str = "What needs my attention?") -> None:
        self.text = text
        self.heard = array("f")
        self.said: list[str] = []
        self.fails: Exception | None = None

    def new_ear(self) -> FakeEar:
        return FakeEar()

    def prepare(self) -> None: ...

    def hear(self, samples: array[float]) -> str:
        self.heard = samples
        return self.text

    def say(self, text: str) -> Sound:
        if self.fails:
            raise self.fails
        self.said.append(text)
        return Sound(array("f", [len(self.said)]), 100)

    def release(self) -> None: ...


class Room:
    """What the microphone hears. The last block goes on for ever."""

    def __init__(self, *blocks: array[float]) -> None:
        self.blocks = blocks
        self.read = 0
        self.closed = False
        self.played: list[float] = []

    def microphone(self) -> Iterator[array[float]]:
        try:
            while True:
                self.read += 1
                yield self.blocks[min(self.read, len(self.blocks)) - 1]
        finally:
            self.closed = True

    def play(self, samples: array[float], rate: int, stop: Event) -> None:
        self.played.append(samples[0])


def kit(room: Room, speech: FakeSpeech) -> VoiceKit:
    return VoiceKit(VoiceModels(Path("unused"), ()), speech, room.microphone, room.play)


def test_a_question_ends_with_a_pause_and_the_microphone_is_off() -> None:
    room, speech = Room(QUIET, LOUD, QUIET, LOUD, QUIET), FakeSpeech(" What  needs\nmy attention? ")
    assert hear_question(kit(room, speech), Event()) == "What needs my attention?"
    assert room.read == 6 and room.closed
    assert len(speech.heard) == 60, "also the pause in the middle"
    assert len(room.played) == 1, "the tone before the microphone listens"


@pytest.mark.parametrize(
    ("block", "seconds", "says"),
    [
        (QUIET, WAIT_FOR_SPEECH_S, "nobody speak"),
        (array("f", [0.0]), WAIT_FOR_SPEECH_S, "no sound"),
    ],
)
def test_nobody_speaks(block: array[float], seconds: int, says: str) -> None:
    room = Room(block)
    with pytest.raises(NothingHeardError, match=says):
        hear_question(kit(room, FakeSpeech()), Event())
    assert room.closed and room.read == seconds * 10


def test_the_microphone_never_stays_on() -> None:
    room = Room(LOUD)
    hear_question(kit(room, FakeSpeech()), Event())
    assert room.closed and room.read == MAX_QUESTION_S * 10


def test_a_click_ends_the_question_too() -> None:
    room, done = Room(LOUD), Event()
    done.set()
    hear_question(kit(room, FakeSpeech()), done)
    assert room.read == 1


def test_noise_that_is_no_word_is_not_asked() -> None:
    with pytest.raises(NothingHeardError, match="did not understand"):
        hear_question(kit(Room(LOUD, QUIET), FakeSpeech(" . ")), Event())


def test_an_answer_is_cut_into_short_pieces() -> None:
    long = "word " * 100
    found = list(pieces(["One. Two? Dr. Lund", "...", long, "x" * (MAX_PIECE_CHARS + 5)]))
    assert found[:3] == ["One.", "Two?", "Dr. Lund"]
    assert all(0 < len(piece) <= MAX_PIECE_CHARS for piece in found)
    assert " ".join(found[3:-2]).split() == long.split() and found[-1] == "x" * 5


def test_an_answer_is_read_in_order() -> None:
    room, speech = Room(QUIET), FakeSpeech()
    read_aloud(kit(room, speech), ["One. Two.", "Three."], Event())
    assert speech.said == ["One.", "Two.", "Three."] and room.played == [1, 2, 3]


def test_stop_ends_the_reading_at_once() -> None:
    room, speech, stop = Room(QUIET), FakeSpeech(), Event()

    def play(samples: array[float], rate: int, stop: Event) -> None:
        room.played.append(samples[0])
        stop.set()

    voice = kit(room, speech)
    read_aloud(VoiceKit(voice.models, speech, room.microphone, play), ["Go on."] * 50, stop)
    assert room.played == [1] and len(speech.said) < 6


@pytest.mark.parametrize("error", [RuntimeError("Sofia Marin"), VoiceError("The model is gone")])
def test_a_failure_is_told_without_the_text(
    error: Exception, caplog: pytest.LogCaptureFixture
) -> None:
    speech = FakeSpeech()
    speech.fails = error
    with pytest.raises(VoiceError) as raised:
        read_aloud(kit(Room(QUIET), speech), ["Sofia Marin wants an answer."], Event())
    assert "Sofia" not in str(raised.value) + caplog.text


def test_broken_speakers_do_not_leave_the_maker_waiting() -> None:
    def play(samples: array[float], rate: int, stop: Event) -> None:
        raise VoiceError("The speakers do not answer")

    voice = kit(Room(QUIET), FakeSpeech())
    broken = VoiceKit(voice.models, voice.speech, voice.microphone, play)
    started = time.monotonic()
    with pytest.raises(VoiceError, match="speakers"):
        read_aloud(broken, ["Go on."] * 50, Event())
    assert time.monotonic() - started < 5


def test_sound_is_turned_into_numbers_and_back() -> None:
    samples = to_floats(to_bytes(array("f", [0.0, 0.5, -1.0, 7.0])))
    assert [round(sample, 2) for sample in samples] == [0, 0.5, -1, 1]


# ---------------------------------------------------------------- models

CONTENT = {"a/one": b"1" * 3000, "a/two": b"2" * 500}


def model_files() -> tuple[ModelFile, ...]:
    return tuple(
        ModelFile(name, f"repo|v1|{name}", len(data), hashlib.sha256(data).hexdigest())
        for name, data in CONTENT.items()
    )


def from_web(answers: dict[str, bytes]) -> Callable[[str], BinaryIO]:
    def open_url(url: str) -> BinaryIO:
        assert url.startswith("https://huggingface.co/repo/resolve/v1/")
        return io.BytesIO(answers[url.partition("/v1/")[2]])

    return open_url


def settled(models: VoiceModels) -> None:
    models.begin()
    deadline = time.monotonic() + 10
    while models.state().percent is not None:
        assert time.monotonic() < deadline
        time.sleep(0.01)


def test_the_models_are_downloaded_once_and_deleted(tmp_path: Path) -> None:
    asked: list[str] = []

    def open_url(url: str) -> BinaryIO:
        asked.append(url)
        return from_web(CONTENT)(url)

    models = VoiceModels(tmp_path / "voice", model_files(), open_url)
    assert not models.state().ready
    settled(models)
    assert models.state().ready and (tmp_path / "voice/a/one").read_bytes() == CONTENT["a/one"]
    settled(models)
    assert len(asked) == 2
    models.delete()
    assert not models.state().ready and not (tmp_path / "voice" / "a").exists()


@pytest.mark.parametrize(
    ("data", "says"),
    [(b"9" * 500, "not the one"), (b"2" * 499, "stopped"), (b"2" * 501, "not the one")],
)
def test_a_wrong_file_is_never_used(tmp_path: Path, data: bytes, says: str) -> None:
    models = VoiceModels(tmp_path, model_files(), from_web({**CONTENT, "a/two": data}))
    settled(models)
    state = models.state()
    assert not state.ready and says in (state.problem or "")
    assert [path.name for path in (tmp_path / "a").iterdir()] == ["one"], "and no rest of it"


def test_a_download_can_be_called_off(tmp_path: Path) -> None:
    go, asked = Event(), Event()

    class Slow(io.BytesIO):
        def read(self, size: int | None = -1) -> bytes:
            asked.set()
            go.wait(10)
            return super().read(size)

    models = VoiceModels(tmp_path, model_files(), lambda url: Slow(CONTENT["a/one"]))
    models.begin()
    assert asked.wait(10)
    models.delete()
    go.set()
    deadline = time.monotonic() + 10
    while list(tmp_path.rglob("*.part")):
        assert time.monotonic() < deadline
        time.sleep(0.01)
    assert models.state() == models.state().__class__(False)
    assert not (tmp_path / "a" / "one").exists()


def test_every_model_file_names_one_version() -> None:
    for file in FILES:
        assert len(file.source.split("|")[1]) == 40 and len(file.sha256) == 64
        assert file.url.startswith("https://huggingface.co/")


def test_what_is_said_ends_with_a_whole_sentence() -> None:
    assert _sentence("Sign the contract") == "Sign the contract."
    assert _sentence("Can you come?") == "Can you come?"
    long = "This is one sentence. " * 60
    (line,) = _speakable([long])
    assert MAX_LINE_CHARS - 25 < len(line) <= MAX_LINE_CHARS
    assert line.endswith("one sentence.")
    (line,) = _speakable(["word " * 300])
    assert line.endswith("word")
