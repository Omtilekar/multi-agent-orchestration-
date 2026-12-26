"""Turns speech into text and text into speech with sherpa-onnx, on the processor.

Not on the graphics card: that belongs to the language model, and a second model there costs seconds after each pause (ADR 0027).
sherpa-onnx is imported late, so that nobody waits for it who does not use the voice.
"""

from __future__ import annotations

import os
from array import array
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from threading import RLock
from typing import Any, Protocol

from harness.voice.errors import VoiceError
from harness.voice.sound import RATE

PAUSE_S = 1.2
"""The user is done after so much silence."""
_VOICE = 0
_STEPS = 5
_SPEED = 1.05
MAX_THREADS = 4


@dataclass(frozen=True)
class Sound:
    samples: array[float] = field(repr=False)
    rate: int


class Ear(Protocol):
    """Notices when the user begins and ends to speak."""

    started: bool
    finished: bool

    def listen(self, block: array[float]) -> None: ...


class Speech(Protocol):
    def new_ear(self) -> Ear: ...

    def prepare(self) -> None:
        """Load what `hear` needs."""

    def hear(self, samples: array[float]) -> str: ...

    def say(self, text: str) -> Sound: ...

    def release(self) -> None:
        """Give the memory back. What is needed again is loaded again."""


def _threads() -> int:
    return max(1, min(MAX_THREADS, (os.cpu_count() or 2) // 2))


class _SileroEar:
    def __init__(self, model: Path) -> None:
        import sherpa_onnx

        config = sherpa_onnx.VadModelConfig()
        config.silero_vad.model = str(model)
        config.silero_vad.min_silence_duration = PAUSE_S
        config.silero_vad.max_speech_duration = 60  # `record` has a limit of its own
        config.sample_rate = RATE
        self._detector = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        self.started = self.finished = False

    def listen(self, block: array[float]) -> None:
        self._detector.accept_waveform(block)
        self.started = self.started or self._detector.is_speech_detected()
        if not self._detector.empty():  # a part that has ended
            self.started = self.finished = True


class LocalSpeech:
    def __init__(self, folder: Path) -> None:
        self._folder = folder
        self._lock = RLock()
        """One at a time: each uses several cores already."""
        self._ears: Any = None
        self._voice: Any = None

    def _path(self, name: str) -> str:
        return str(self._folder / name)

    def new_ear(self) -> Ear:
        return _load(lambda: _SileroEar(self._folder / "pause" / "silero_vad_v5.onnx"))

    def prepare(self) -> None:
        with self._lock:
            if self._ears is None:
                self._ears = _load(self._open_ears)

    def _open_ears(self) -> Any:
        import sherpa_onnx

        return sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=self._path("hear/encoder.int8.onnx"),
            decoder=self._path("hear/decoder.int8.onnx"),
            joiner=self._path("hear/joiner.int8.onnx"),
            tokens=self._path("hear/tokens.txt"),
            num_threads=_threads(),
            model_type="nemo_transducer",
        )

    def _open_voice(self) -> Any:
        import sherpa_onnx

        model = sherpa_onnx.OfflineTtsModelConfig()
        model.num_threads = _threads()
        own = model.supertonic
        own.duration_predictor = self._path("say/duration_predictor.int8.onnx")
        own.text_encoder = self._path("say/text_encoder.int8.onnx")
        own.vector_estimator = self._path("say/vector_estimator.int8.onnx")
        own.vocoder = self._path("say/vocoder.int8.onnx")
        own.tts_json = self._path("say/tts.json")
        own.unicode_indexer = self._path("say/unicode_indexer.bin")
        own.voice_style = self._path("say/voice.bin")
        return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=model))

    def hear(self, samples: array[float]) -> str:
        with self._lock:
            self.prepare()
            stream = self._ears.create_stream()
            stream.accept_waveform(RATE, samples)
            self._ears.decode_stream(stream)
            return str(stream.result.text)

    def say(self, text: str) -> Sound:
        import sherpa_onnx

        with self._lock:
            if self._voice is None:
                self._voice = _load(self._open_voice)
            how = sherpa_onnx.GenerationConfig()
            how.sid, how.num_steps, how.speed = _VOICE, _STEPS, _SPEED
            how.extra = {"lang": "en"}
            made = self._voice.generate(text, how)
        return Sound(array("f", made.samples), made.sample_rate)

    def release(self) -> None:
        with self._lock:
            self._ears = self._voice = None


def _load[T](load: Callable[[], T]) -> T:
    try:
        return load()
    except Exception as error:
        raise VoiceError(
            f"The speech model could not be loaded ({type(error).__name__}). Switch voice off and on again"
        ) from None
