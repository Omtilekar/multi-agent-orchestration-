"""One question by voice, and one answer aloud. Knows nothing about agents, pages or sound cards."""

from __future__ import annotations

import logging
import math
import re
from array import array
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextlib import closing, suppress
from dataclasses import dataclass
from queue import Empty, Full, Queue
from threading import Event, Thread

from harness.voice.errors import NothingHeardError, VoiceError
from harness.voice.models import VoiceModels
from harness.voice.sound import BLOCK_S, RATE
from harness.voice.speech import Ear, Sound, Speech

logger = logging.getLogger(__name__)

WAIT_FOR_SPEECH_S = 8
MAX_QUESTION_S = 30
MAX_PIECE_CHARS = 250
_LOOK_S = 0.1
_TONE_S = 0.15
_SENTENCE_END = re.compile(r"(?<=[.!?;])(?<!\b[MD]r\.)(?<!\bMs\.)(?<!\bMrs\.)\s+")
_NO_LETTER = re.compile(r"[^\w]+")

type Samples = array[float]
type Microphone = Callable[[], Iterator[Samples]]
type Speakers = Callable[[Samples, int, Event], None]


@dataclass(frozen=True)
class VoiceKit:
    models: VoiceModels
    speech: Speech
    microphone: Microphone
    play: Speakers


def tone() -> array[float]:
    """Tells the user, who may not look at the page, that the microphone is about to listen."""
    count = int(RATE * _TONE_S)
    return array(
        "f",
        (
            0.2 * math.sin(math.pi * i / count) * math.sin(2 * math.pi * 660 * i / RATE)
            for i in range(count)
        ),
    )


def record(ear: Ear, microphone: Microphone, done: Event) -> array[float]:
    """What the user says, until a pause, until `done` is set, or until it is too long."""
    heard: array[float] = array("f")
    with closing(microphone()) as blocks:  # type: ignore[type-var]  # every generator can be closed
        for number, block in enumerate(blocks, 1):
            heard.extend(block)
            ear.listen(block)
            seconds = number * BLOCK_S
            if done.is_set() or ear.finished or seconds >= MAX_QUESTION_S:
                break
            if not ear.started and seconds >= WAIT_FOR_SPEECH_S:
                break
    if not any(heard):  # not even noise
        raise NothingHeardError(
            "The microphone gives no sound. In the Windows settings under Privacy and security, Microphone, let"
            " desktop apps use it, and check that it is not muted"
        )
    if not ear.started:
        raise NothingHeardError("I heard nobody speak. Come closer to the microphone and try again")
    return heard


def hear_question(
    kit: VoiceKit, done: Event, understand: Callable[[Samples], str] | None = None
) -> str:
    """The model is loaded while the user speaks. `understand` can be given to do more around `Speech.hear`."""
    loader = Thread(target=_prepare, args=(kit.speech,), daemon=True)
    loader.start()
    try:
        ear = kit.speech.new_ear()
        kit.play(tone(), RATE, done)
        samples = record(ear, kit.microphone, done)
    finally:
        loader.join()  # else it could load the model after the caller has given the memory back
    text = " ".join((understand or kit.speech.hear)(samples).split())
    if not _NO_LETTER.sub("", text):
        raise NothingHeardError("I did not understand that. Please say it again")
    return text


def _prepare(speech: Speech) -> None:
    try:
        speech.prepare()
    except Exception as error:  # the real call says it to the user
        logger.warning("the speech model was not loaded early: %s", type(error).__name__)


def pieces(lines: Iterable[str]) -> Iterator[str]:
    """Short enough that the first words are heard soon. Cut at the end of sentences, else between words."""
    for line in lines:
        for sentence in _SENTENCE_END.split(line.strip()):
            rest = sentence
            while len(rest) > MAX_PIECE_CHARS:
                cut = rest.rfind(" ", 1, MAX_PIECE_CHARS)
                cut = cut if cut > 0 else MAX_PIECE_CHARS
                yield rest[:cut]
                rest = rest[cut:].strip()
            if _NO_LETTER.sub("", rest):
                yield rest


def read_aloud(kit: VoiceKit, lines: Sequence[str], stop: Event) -> None:
    """Makes the next sentence while one is played, so that there are no gaps. Returns early once `stop` is set."""
    ready: Queue[Sound | VoiceError | None] = Queue(maxsize=2)
    over = Event()

    def put(item: Sound | VoiceError | None) -> None:
        while not (stop.is_set() or over.is_set()):
            with suppress(Full):
                return ready.put(item, timeout=_LOOK_S)

    def make() -> None:
        try:
            for piece in pieces(lines):
                if stop.is_set() or over.is_set():
                    return
                put(kit.speech.say(piece))
            put(None)
        except VoiceError as error:
            put(error)
        except Exception as error:  # the message could quote the text
            logger.warning("speaking failed: %s", type(error).__name__)
            put(VoiceError("This could not be read aloud"))

    maker = Thread(target=make, daemon=True)
    maker.start()
    try:
        while not stop.is_set():
            try:
                item = ready.get(timeout=_LOOK_S)
            except Empty:
                continue
            if item is None:
                return
            if isinstance(item, VoiceError):
                raise item
            kit.play(item.samples, item.rate, stop)
    finally:
        over.set()
        maker.join()
