"""The speech models: which files they are, and how they get onto this PC.

Only a click of the user downloads them. The requests hold nothing personal, and no file is used that differs from the one we
tried: each address names one version, and the SHA-256 of each file is known.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from threading import Lock, Thread
from typing import BinaryIO
from urllib.request import urlopen

from harness.storage.database import database_path
from harness.voice.errors import VoiceError

logger = logging.getLogger(__name__)

_HOST = "https://huggingface.co"
_SILENCE_S = 60
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class ModelFile:
    name: str
    """In our folder."""
    source: str
    """The repository, version and file."""
    size: int
    sha256: str

    @property
    def url(self) -> str:
        repository, version, file = self.source.split("|")
        return f"{_HOST}/{repository}/resolve/{version}/{file}"


def _files(
    folder: str, repository: str, version: str, files: dict[str, tuple[int, str]]
) -> tuple[ModelFile, ...]:
    return tuple(
        ModelFile(f"{folder}/{name}", f"{repository}|{version}|{name}", size, sha256)
        for name, (size, sha256) in files.items()
    )


FILES = (
    # Hears where speech begins and ends. MIT license.
    *_files(
        "pause",
        "csukuangfj/vad",
        "fba88cd2e921609e7675c3aaf51e0b9b295da4bc",
        {
            "silero_vad_v5.onnx": (
                2313101,
                "6b99cbfd39246b6706f98ec13c7c50c6b299181f2474fa05cbc8046acc274396",
            )
        },
    ),
    # Turns speech into text: NVIDIA Parakeet TDT 0.6B v2. CC BY 4.0.
    *_files(
        "hear",
        "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8",
        "c71fb9dd741f3f98f5149db796c59affd29341f3",
        {
            "encoder.int8.onnx": (
                652282309,
                "928beda4b0aeebed5f577a60d7047a798228073fc3d32782ed3e7526f5760353",
            ),
            "decoder.int8.onnx": (
                7257753,
                "4d097bae3bac5c96018d5293ba39f1b657296102b142affda40378f38b020f41",
            ),
            "joiner.int8.onnx": (
                1739080,
                "77a29f3e5ac7d37074e0af465391b80f314015d5b97f0f90c6c7767f1d56f428",
            ),
            "tokens.txt": (
                9384,
                "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d",
            ),
        },
    ),
    # Turns text into speech: Supertonic 3. OpenRAIL-M license.
    *_files(
        "say",
        "csukuangfj2/sherpa-onnx-supertonic-3-tts-int8-2026-05-11",
        "cca5a0e6c96e1d2c720986bf7e75fcc81dee3ae4",
        {
            "duration_predictor.int8.onnx": (
                3700147,
                "c3eb91414d5ff8a7a239b7fe9e34e7e2bf8a8140d8375ffb14718b1c639325db",
            ),
            "text_encoder.int8.onnx": (
                36416150,
                "c7befd5ea8c3119769e8a6c1486c4edc6a3bc8365c67621c881bbb774b9902ff",
            ),
            "vector_estimator.int8.onnx": (
                78400833,
                "20cd86fa5c6effedfda0e7cffe5b0569ca401c440a0c3a1d72bf39286c0db3fd",
            ),
            "vocoder.int8.onnx": (
                25991073,
                "e923d60f53f95eb1ce235f1dc33ec56d9c057823c96fa6f8acf98f32b0da6152",
            ),
            "tts.json": (
                8253,
                "42078d3aef1cd43ab43021f3c54f47d2d75ceb4e75f627f118890128b06a0d09",
            ),
            "unicode_indexer.bin": (
                262144,
                "8402ca48e5189a8950138580b0fff64db6f072f24ac07cd54ba8b2fbb9883b30",
            ),
            "voice.bin": (
                517168,
                "67d5209b0ee8ce6c74105ffbe12fe6a7628aea3b4ba2fcb308a4a67938a93ce8",
            ),
        },
    ),
)
DOWNLOAD_MB = round(sum(file.size for file in FILES) / 1e6, -1)


def voice_folder() -> Path:
    """The same for made-up and real data, because the models hold neither."""
    return database_path().with_name("voice")


@dataclass(frozen=True)
class VoiceState:
    ready: bool
    percent: int | None = None
    """Of the download that is on its way. None if none is."""
    problem: str | None = None


class VoiceModels:
    """Knows whether the models are there, gets them in the background, and deletes them."""

    def __init__(
        self,
        folder: Path,
        files: tuple[ModelFile, ...] = FILES,
        open_url: Callable[[str], BinaryIO] | None = None,
    ) -> None:
        self.folder = folder
        self._files = files
        self._open = open_url or _open
        self._lock = Lock()
        self._download = 0
        """Counts them, so that one that was called off ends."""
        self._percent: int | None = None
        self._problem: str | None = None

    def state(self) -> VoiceState:
        with self._lock:
            if self._percent is not None:
                return VoiceState(False, self._percent)
            return VoiceState(all(map(self._is_there, self._files)), problem=self._problem)

    def _is_there(self, file: ModelFile) -> bool:
        """By its size only: it got its name after its content was compared."""
        try:
            return (self.folder / file.name).stat().st_size == file.size
        except OSError:
            return False

    def begin(self) -> None:
        """A second call meanwhile does nothing."""
        with self._lock:
            if self._percent is not None:
                return
            self._percent, self._problem = 0, None
            self._download += 1
            number = self._download
        Thread(target=self._run, args=(number,), daemon=True).start()

    def delete(self) -> None:
        """Ends a download too."""
        with self._lock:
            self._download += 1
            self._percent = self._problem = None
            for file in self._files:
                path = self.folder / file.name
                try:
                    path.unlink(missing_ok=True)
                    with suppress(OSError):  # not empty yet, or gone already
                        path.parent.rmdir()
                except OSError:  # Windows does not delete a file that is in use
                    self._problem = "Not everything could be deleted. Try again in a minute."

    def _run(self, number: int) -> None:
        problem = None
        try:
            self._get_all(number)
        except VoiceError as error:
            problem = f"{error}."
        except (OSError, HTTPException) as error:
            logger.warning("speech models: %s", type(error).__name__)
            problem = "The download stopped. Check the internet connection and the free space on the drive, and try again."
        except Exception as error:
            logger.warning("speech models: %s", type(error).__name__)
            problem = f"This did not work: {type(error).__name__}."
        with self._lock:
            if number == self._download:
                self._percent, self._problem = None, problem

    def _get_all(self, number: int) -> None:
        whole = sum(file.size for file in self._files)
        done = 0
        for file in self._files:
            if not self._is_there(file):
                self._get(file, number, done, whole)
            done += file.size

    def _get(self, file: ModelFile, number: int, done: int, whole: int) -> None:
        path = self.folder / file.name
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f"{path.name}.{number}.part")
        digest, size = hashlib.sha256(), 0
        try:
            with self._open(file.url) as source, part.open("wb") as target:
                while chunk := source.read(_CHUNK):
                    size += len(chunk)
                    if size > file.size:
                        break
                    digest.update(chunk)
                    target.write(chunk)
                    with self._lock:
                        if number != self._download:
                            return
                        self._percent = (done + size) * 100 // whole
            if size < file.size:
                raise OSError("the connection ended early")
            if digest.hexdigest() != file.sha256:
                raise VoiceError(
                    "A downloaded file is not the one that was expected, so it is not used"
                )
            with self._lock:
                if number == self._download:
                    part.replace(path)
        finally:
            part.unlink(missing_ok=True)


def _open(url: str) -> BinaryIO:
    # Only addresses from FILES get here.
    response: BinaryIO = urlopen(url, timeout=_SILENCE_S)  # noqa: S310
    return response
