"""Compares programs that turn speech into text and back, on the processor of this PC.

    uv run --no-project --python 3.12 --with sherpa-onnx==2.0.4 --with huggingface_hub --with soundfile --with pyarrow
        bench/speech.py --models <empty folder> --out bench/speech_results.json

Everything that is spoken is made up, or from LibriSpeech, a public collection of people who read books aloud.
Downloads about 1.6 GB.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlretrieve

import numpy as np
import pyarrow.parquet as pq
import sherpa_onnx
import soundfile
from huggingface_hub import snapshot_download

THREADS = 4
RATE = 16_000
HEARS = {
    "Parakeet TDT 0.6B v2 int8": ("csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8", None),
    "Moonshine base v2 int8": ("csukuangfj2/sherpa-onnx-moonshine-base-en-quantized-2026-02-27", None),
    "Whisper base.en int8": ("csukuangfj/sherpa-onnx-whisper-base.en", ["*int8*", "*tokens*"]),
    "Whisper small.en int8": ("csukuangfj/sherpa-onnx-whisper-small.en", ["*int8*", "*tokens*"]),
}
SPEAKS = {
    "Supertonic 3 int8": "csukuangfj2/sherpa-onnx-supertonic-3-tts-int8-2026-05-11",
    "Kitten mini v0.8": "csukuangfj2/kitten-mini-en-v0_8",
    "Piper lessac medium": "csukuangfj/vits-piper-en_US-lessac-medium",
    "Kokoro 82M int8": "csukuangfj/kokoro-int8-multi-lang-v1_0",
}
WINDOWS = "Windows voice"
QUESTIONS = [
    "Give me my morning briefing.",
    "What needs my attention?",
    "What needs my attention today?",
    "Did Sofia write to me about the project report?",
    "What did Daniel say in Slack about the release?",
    "Is there any news about new models from Anthropic?",
    "Summarize the latest news about Nvidia.",
    "When is the deadline for the scholarship application?",
    "Did my landlord answer about the broken heater?",
    "Do I have any unread mail from the university?",
    "What did they decide in the design channel?",
    "Which emails do I still have to answer?",
    "Has the library sent a reminder about my books?",
    "What is new in open source language models?",
    "Did Priya confirm the meeting on Thursday?",
    "Are there any invoices that I have to pay this week?",
    "What did Marcus ask me to review?",
    "Was there a message from the bank?",
    "Is anything urgent in my inbox?",
    "Tell me about the emails from the housing office.",
]
ANSWERS = [
    "You have two emails that need a reply today.",
    "Sofia asks whether you can send the project report before Friday.",
    "The library reminds you to bring back three books.",
    "Daniel says that the release moves to next Wednesday.",
    "Priya confirmed the meeting on Thursday afternoon.",
    "The housing office needs your signature by the end of the month.",
    "Three newsletters were left out, because they are adverts.",
    "One email looks suspicious, so read it yourself.",
    "In the design channel, Marcus asked for your opinion about the new logo.",
    "No other email needs your attention.",
]
VOICES = (2, 13, 21, 26, 31, 33)
"""Of Kokoro: women and men, American, British and Indian."""
WORD_LIST = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/lexicon-en-us.txt"
"""How words are said, for Kitten and Piper. sherpa-onnx has no espeak since 2.0 and leaves out words without an entry."""
ASKER_WORDS = """emails ˈ i m ˌ A l z
invoices ˈ ɪ n v ˌ Y s ᵻ z
marcus m ˈ ɑ ɹ k ə s
priya p ɹ ˈ i ə
"""
"""Words of the questions that the list of Kokoro lacks. Only for asking: the comparison of voices goes without."""


def words(text: str) -> list[str]:
    text = text.lower().replace("e-mail", "email").replace("\u2019", "'")
    return re.sub(r"[^a-z0-9' ]+", " ", text).split()


def wrong_words(right: list[str], heard: list[str]) -> int:
    """How many words must be changed, added or taken out."""
    row = list(range(len(heard) + 1))
    for i, a in enumerate(right, 1):
        before, row[0] = row[0], i
        for j, b in enumerate(heard, 1):
            before, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, before + (a != b))
    return row[-1]


def at_rate(samples: np.ndarray, rate: int) -> np.ndarray:
    if rate == RATE:
        return samples.astype(np.float32)
    count = int(len(samples) * RATE / rate)
    places = np.arange(count) * rate / RATE
    if rate > RATE:  # a plain mean first, against the tones that the lower rate cannot hold
        width = max(1, round(rate / RATE))
        samples = np.convolve(samples, np.ones(width) / width, "same")
    return np.interp(places, np.arange(len(samples)), samples).astype(np.float32)


def noisy(samples: np.ndarray, seed: int, decibels: float = 10) -> np.ndarray:
    """With the hum of a room, much louder than in a quiet one."""
    white = np.random.default_rng(seed).normal(size=len(samples))
    spectrum = np.fft.rfft(white) / np.sqrt(np.arange(len(white) // 2 + 1) + 1)
    hum = np.fft.irfft(spectrum, len(white))
    power = np.mean(samples**2) / 10 ** (decibels / 10)
    return (samples + hum * np.sqrt(power / np.mean(hum**2))).astype(np.float32)


def open_ears(name: str, folder: Path) -> sherpa_onnx.OfflineRecognizer:
    def path(pattern: str) -> str:
        return str(next(folder.glob(pattern)))

    make = sherpa_onnx.OfflineRecognizer
    if name.startswith("Parakeet"):
        return make.from_transducer(
            encoder=path("encoder*.onnx"),
            decoder=path("decoder*.onnx"),
            joiner=path("joiner*.onnx"),
            tokens=path("tokens.txt"),
            num_threads=THREADS,
            model_type="nemo_transducer",
        )
    if name.startswith("Moonshine"):
        return make.from_moonshine_v2(
            encoder=path("encoder*.ort"),
            decoder=path("decoder*.ort"),
            tokens=path("tokens.txt"),
            num_threads=THREADS,
        )
    return make.from_whisper(
        encoder=path("*encoder*"),
        decoder=path("*decoder*"),
        tokens=path("*tokens*"),
        num_threads=THREADS,
    )


def hear(ears: sherpa_onnx.OfflineRecognizer, samples: np.ndarray) -> str:
    stream = ears.create_stream()
    stream.accept_waveform(RATE, samples)
    ears.decode_stream(stream)
    return str(stream.result.text)


def open_voice(name: str, folder: Path, more_words: Path | None = None) -> sherpa_onnx.OfflineTts:
    def path(file: str) -> str:
        return str(folder / file)

    word_list = folder.parent / "lexicon-en-us" / "lexicon-en-us.txt"
    if not word_list.exists():
        word_list.parent.mkdir(exist_ok=True)
        urlretrieve(WORD_LIST, word_list)
    model = sherpa_onnx.OfflineTtsModelConfig()
    model.num_threads = THREADS
    if name.startswith("Supertonic"):
        own = model.supertonic
        own.duration_predictor = path("duration_predictor.int8.onnx")
        own.text_encoder = path("text_encoder.int8.onnx")
        own.vector_estimator = path("vector_estimator.int8.onnx")
        own.vocoder = path("vocoder.int8.onnx")
        own.tts_json, own.unicode_indexer = path("tts.json"), path("unicode_indexer.bin")
        own.voice_style = path("voice.bin")
    elif name.startswith("Kitten"):
        own = model.kitten
        own.model, own.voices = path("model.onnx"), path("voices.bin")
        own.tokens, own.lexicon = path("tokens.txt"), str(word_list)
    elif name.startswith("Piper"):
        own = model.vits
        own.model = path("en_US-lessac-medium.onnx")
        own.tokens, own.lexicon = path("tokens.txt"), str(word_list)
    else:
        own = model.kokoro
        own.model, own.voices = path("model.int8.onnx"), path("voices.bin")
        own.tokens, own.data_dir = path("tokens.txt"), path("espeak-ng-data")
        own.lexicon = ",".join([path("lexicon-us-en.txt"), *([str(more_words)] if more_words else [])])
    return sherpa_onnx.OfflineTts(sherpa_onnx.OfflineTtsConfig(model=model))


def say(voice: sherpa_onnx.OfflineTts, name: str, text: str, sid: int = 0) -> tuple[np.ndarray, int]:
    if name.startswith("Supertonic"):
        config = sherpa_onnx.GenerationConfig()
        config.sid, config.num_steps, config.speed = sid, 5, 1.0
        config.extra = {"lang": "en"}
        audio = voice.generate(text, config)
    else:
        audio = voice.generate(text, sid=sid, speed=1.0)
    return np.array(audio.samples, dtype=np.float32), audio.sample_rate


def say_with_windows(text: str) -> tuple[np.ndarray, int]:
    script = (
        "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        "$m = New-Object IO.MemoryStream; $s.SetOutputToWaveStream($m); $s.Speak($env:SAY); $s.Dispose();"
        "[Console]::Out.Write([Convert]::ToBase64String($m.ToArray()))"
    )
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, "SAY": text},
        capture_output=True,
        check=True,
    )
    return soundfile.read(io.BytesIO(base64.b64decode(done.stdout)), dtype="float32")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()

    def get(repo: str, patterns: list[str] | None = None, kind: str = "model") -> Path:
        folder = args.models / repo.split("/")[1]
        return Path(snapshot_download(repo, repo_type=kind, local_dir=folder, allow_patterns=patterns))

    results: dict[str, object] = {"threads": THREADS, "sherpa_onnx": sherpa_onnx.__version__}

    # ------------------------------------------------ what is to be heard
    more_words = args.models / "asker-words.txt"
    more_words.write_text(ASKER_WORDS, encoding="utf-8")
    asker = open_voice("Kokoro", get(SPEAKS["Kokoro 82M int8"]), more_words)
    sets: dict[str, list[tuple[str, np.ndarray]]] = {
        "questions": [],
        "questions, loud room": [],
        "people reading": [],
    }
    for number, text in enumerate(QUESTIONS):
        samples = at_rate(*say(asker, "Kokoro", text, VOICES[number % len(VOICES)]))
        sets["questions"].append((text, samples))
        sets["questions, loud room"].append((text, noisy(samples, number)))
    table = next(get("hf-internal-testing/librispeech_asr_dummy", kind="dataset").rglob("*.parquet"))
    for row in pq.read_table(table).to_pylist():
        samples, rate = soundfile.read(io.BytesIO(row["audio"]["bytes"]), dtype="float32")
        sets["people reading"].append((row["text"], at_rate(samples, rate)))

    # ------------------------------------------------ hearing
    hearing: dict[str, object] = {}
    best = None
    for name, (repo, patterns) in HEARS.items():
        folder = get(repo, patterns)
        size = sum(f.stat().st_size for f in folder.rglob("*") if f.suffix in (".onnx", ".ort"))
        started = time.perf_counter()
        ears = open_ears(name, folder)
        hear(ears, np.zeros(RATE, dtype=np.float32))
        result: dict[str, object] = {
            "megabytes": size // 10**6,
            "load_s": round(time.perf_counter() - started, 2),
        }
        for kind, spoken in sets.items():
            wrong = total = exact = 0
            times, mistakes = [], []
            for text, samples in spoken:
                started = time.perf_counter()
                heard = hear(ears, samples)
                times.append(time.perf_counter() - started)
                errors = wrong_words(words(text), words(heard))
                wrong, total, exact = wrong + errors, total + len(words(text)), exact + (errors == 0)
                if errors and kind != "people reading":
                    mistakes.append([text, heard])
            seconds = sum(len(samples) for _, samples in spoken) / RATE
            result[kind] = {
                "wrong_words_percent": round(100 * wrong / total, 1),
                "all_words_right": f"{exact} of {len(spoken)}",
                "median_s": round(statistics.median(times), 2),
                "longest_s": round(max(times), 2),
                "times_real_time": round(seconds / sum(times), 1),
                "mistakes": mistakes,
            }
        hearing[name] = result
        best = best or ears
        print(name, json.dumps(result), flush=True)
    results["hearing"] = hearing

    # ------------------------------------------------ speaking
    speaking: dict[str, object] = {}
    samples_dir = args.models / "samples"
    samples_dir.mkdir(exist_ok=True)
    for name in [*SPEAKS, WINDOWS] if sys.platform == "win32" else list(SPEAKS):
        voice, size = None, 0
        started = time.perf_counter()
        if name != WINDOWS:
            folder = get(SPEAKS[name])
            size = sum(
                f.stat().st_size for f in folder.rglob("*") if ".cache" not in f.parts and f.is_file()
            )
            started = time.perf_counter()
            voice = open_voice(name, folder)
            say(voice, name, "Ready.")
        load = time.perf_counter() - started
        wrong = total = 0
        times, lengths, mistakes = [], [], []
        for number, text in enumerate(ANSWERS):
            started = time.perf_counter()
            samples, rate = say(voice, name, text) if voice else say_with_windows(text)
            times.append(time.perf_counter() - started)
            lengths.append(len(samples) / rate)
            if number == 1:
                soundfile.write(samples_dir / f"{name.split()[0].lower()}.wav", samples, rate)
            heard = hear(best, at_rate(samples, rate))
            errors = wrong_words(words(text), words(heard))
            wrong, total = wrong + errors, total + len(words(text))
            if errors:
                mistakes.append([text, heard])
        speaking[name] = {
            "megabytes": size // 10**6,
            "load_s": round(load, 2),
            "median_s": round(statistics.median(times), 2),
            "times_real_time": round(sum(lengths) / sum(times), 1),
            "wrong_words_percent": round(100 * wrong / total, 1),
            "mistakes": mistakes,
        }
        print(name, json.dumps(speaking[name]), flush=True)
    results["speaking"] = speaking
    args.out.write_text(json.dumps(results, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
