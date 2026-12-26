"""Listens and speaks, on the processor of this PC only (ADR 0028)."""

from harness.voice.errors import NothingHeardError, VoiceError
from harness.voice.models import VoiceModels, VoiceState, voice_folder
from harness.voice.speech import LocalSpeech, Sound, Speech
from harness.voice.talk import Samples, VoiceKit, hear_question, read_aloud

__all__ = [
    "LocalSpeech",
    "NothingHeardError",
    "Samples",
    "Sound",
    "Speech",
    "VoiceError",
    "VoiceKit",
    "VoiceModels",
    "VoiceState",
    "hear_question",
    "read_aloud",
    "voice_folder",
]
