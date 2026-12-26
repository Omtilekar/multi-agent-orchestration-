"""The voice of the home page: listens after a click, asks the agents, and reads the answer aloud.

Only one conversation at a time. What was said is never kept as sound, and its text only until the next question, apart from the
list of tasks, which holds every question.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from threading import Event
from typing import TYPE_CHECKING

from harness.agents.aloud import answer_aloud, say_briefing, wants_briefing
from harness.agents.run import Run
from harness.core.tracing import step
from harness.schemas import MAX_GOAL_CHARS, Briefing, StepKind
from harness.schemas.voice import Spoken
from harness.voice import (
    NothingHeardError,
    Samples,
    VoiceKit,
    VoiceState,
    hear_question,
    read_aloud,
)

if TYPE_CHECKING:
    from harness.api.home.desk import Desk, Slot

BRIEFING_QUESTION = "Give me my briefing"


class Stage(StrEnum):
    LISTENING = "listening"
    UNDERSTANDING = "understanding"
    THINKING = "thinking"
    SPEAKING = "speaking"


@dataclass
class Talk:
    answer: Slot[Spoken]
    """Busy from the click until the last word is spoken."""
    stage: Stage
    question: str = field(default="", repr=False)
    """As it was understood, or typed."""
    said: Spoken | None = field(default=None, repr=False)
    """There before it is spoken."""
    done: Event = field(default_factory=Event, repr=False)
    """The user has finished speaking."""
    stop: Event = field(default_factory=Event, repr=False)
    problem: str = ""
    """The answer is there, but could not be read aloud."""


class Talker:
    def __init__(
        self,
        desk: Desk,
        kit: VoiceKit,
        write_briefing: Callable[[Run], Briefing],
        fake_news: Path | None,
    ) -> None:
        self._desk = desk
        self._kit = kit
        self._write_briefing = write_briefing
        self._fake_news = fake_news
        self.talk: Talk | None = None

    @property
    def models(self) -> VoiceState:
        return self._kit.models.state()

    @property
    def busy(self) -> bool:
        return self.talk is not None and self.talk.answer.busy

    def listen(self) -> None:
        def ask(talk: Talk) -> Spoken:
            run = self._desk.new_run()

            def understand(samples: Samples) -> str:
                talk.stage = Stage.UNDERSTANDING
                with step(run.audit, run.run_id, StepKind.TOOL, "understand_speech"):
                    return self._kit.speech.hear(samples)

            question = hear_question(self._kit, talk.done, understand)
            if talk.stop.is_set():
                raise NothingHeardError("Stopped")
            talk.question = question[:MAX_GOAL_CHARS]
            return self._answer(talk, run)

        self._begin(Stage.LISTENING, "", ask)

    def ask(self, question: str) -> None:
        """Typed, or corrected after it was misheard."""
        self._begin(Stage.THINKING, question, lambda talk: self._answer(talk, self._desk.new_run()))

    def brief(self) -> None:
        self.ask(BRIEFING_QUESTION)

    def repeat(self) -> None:
        if self.talk is None or self.talk.said is None:
            return
        said = self.talk.said
        self._begin(Stage.SPEAKING, self.talk.question, lambda talk: self._speak(talk, said), said)

    def finish(self) -> None:
        """The user has said everything."""
        if self.talk:
            self.talk.done.set()

    def stop(self) -> None:
        """The answer stays if it is there. If not, it is dropped once the agents have it: they cannot be stopped halfway."""
        talk = self.talk
        if talk is None:
            return
        talk.done.set()
        talk.stop.set()
        if talk.said is None:
            self.talk = None

    def forget(self) -> None:
        self.stop()
        self.talk = None

    def turn_on(self) -> None:
        self._kit.models.begin()

    def turn_off(self) -> None:
        self.forget()
        self._kit.speech.release()
        self._kit.models.delete()

    def _begin(
        self,
        stage: Stage,
        question: str,
        work: Callable[[Talk], Spoken],
        said: Spoken | None = None,
    ) -> None:
        if self.busy or not self.models.ready:
            return
        talk = self.talk = Talk(self._desk.new_slot(), stage, question, said)

        def run() -> Spoken:
            try:
                return work(talk)
            finally:
                if self.talk is talk or not self.busy:  # else the next one is using them already
                    self._kit.speech.release()

        self._desk.start(talk.answer, run)

    def _answer(self, talk: Talk, run: Run) -> Spoken:
        talk.stage = Stage.THINKING
        if wants_briefing(talk.question):
            said = say_briefing(self._write_briefing(run))
        else:
            explain = self._desk.explain
            said = asyncio.run(answer_aloud(run, talk.question, explain, self._fake_news))
        return self._speak(talk, said)

    def _speak(self, talk: Talk, said: Spoken) -> Spoken:
        talk.said, talk.stage = said, Stage.SPEAKING
        try:
            read_aloud(self._kit, said.lines, talk.stop)
        except Exception as error:  # the answer can still be read on the page
            talk.problem = self._desk.explain(error)
        return said
