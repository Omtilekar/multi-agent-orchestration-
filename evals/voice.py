"""Asks made-up questions with a made-up voice, through the real speech models and the real agents.

    uv run python evals/voice.py

Needs Ollama and its model, and downloads the speech models if they are missing. The microphone and the speakers of the PC are not used,
apart from a moment of silence that shows whether the speakers can be opened. All mail, messages and news are made up.
"""

from __future__ import annotations

import asyncio
import json
import statistics
import sys
import time
from array import array
from collections.abc import Iterator
from threading import Event

from harness import cli
from harness.agents.aloud import answer_aloud, say_briefing, wants_briefing
from harness.schemas.voice import Spoken
from harness.voice import (
    LocalSpeech,
    VoiceKit,
    VoiceModels,
    hear_question,
    read_aloud,
    voice_folder,
)
from harness.voice.sound import BLOCK_S, RATE, has_sound, play

QUESTIONS = [
    "What needs my attention?",
    "Give me my morning briefing.",
    "Is there any news about Quillmind?",
    "What does the school want from me?",
    "What did they say in Slack about the demo account?",
    "When do I have to sign the vendor contract?",
]
_QUIET_S = 0.5


def as_microphone(samples: array[float], rate: int) -> Iterator[array[float]]:
    """In the speed of a real one: some silence, the question, and silence until nobody listens any more."""
    count = int(len(samples) * RATE / rate)
    spoken = array("f", (samples[int(i * rate / RATE)] for i in range(count)))
    hum = array("f", [0.0005, -0.0005] * int(RATE * _QUIET_S / 2))
    sound = hum + spoken
    size, started, number = int(RATE * BLOCK_S), time.monotonic(), 0
    while True:
        number += 1
        time.sleep(max(0, started + number * BLOCK_S - time.monotonic()))
        block = sound[(number - 1) * size : number * size]
        yield block if len(block) == size else hum[:size]


def main() -> int:
    ready = cli._prepare(fake=True)
    if ready is None:
        return 1
    settings, database = ready
    folder = voice_folder()
    models, speech = VoiceModels(folder), LocalSpeech(folder)
    models.begin()
    while (state := models.state()).percent is not None:
        print(f"\rGetting the speech models: {state.percent}%", end="", flush=True)
        time.sleep(1)
    print()
    if not state.ready:
        print(state.problem, file=sys.stderr)
        return 1
    if has_sound():
        play(array("f", [0.0] * RATE), RATE, Event())
        print("The speakers can be opened.")

    results = []
    for question in QUESTIONS:
        asked = speech.say(question)
        speech.release()
        times: dict[str, float] = {}
        talked_s = _QUIET_S + len(asked.samples) / asked.rate

        def heard_sound(
            samples: array[float], rate: int, stop: Event, times: dict[str, float] = times
        ) -> None:
            times.setdefault("sound", time.monotonic())

        kit = VoiceKit(
            models,
            speech,
            lambda asked=asked: as_microphone(asked.samples, asked.rate),
            heard_sound,
        )
        started = time.monotonic()
        understood = hear_question(kit, Event())
        known = time.monotonic()
        run = cli._new_run(settings, database, None)
        if wants_briefing(understood):
            said: Spoken = say_briefing(
                cli._make_briefing(run, cli.BriefingRepository(database), save=False)[0]
            )
        else:
            said = asyncio.run(answer_aloud(run, understood, cli._explain, cli.FAKE_NEWS))
        answered = time.monotonic()
        times.clear()  # the tone before the question was a sound too
        read_aloud(kit, said.lines, Event())
        spoken_at = times["sound"]
        speech.release()
        results.append(
            {
                "asked": question,
                "understood": understood,
                "until_understood_s": round(known - started - talked_s, 1),
                "agents_s": round(answered - known, 1),
                "until_first_word_s": round(spoken_at - answered, 1),
                "wait_s": round(spoken_at - started - talked_s, 1),
                "said": said.lines,
            }
        )
        print(json.dumps(results[-1], indent=1, ensure_ascii=False), flush=True)
    waits = [float(str(result["wait_s"])) for result in results]
    print(
        f"Median from the last word of the question to the first of the answer: {statistics.median(waits)} s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
