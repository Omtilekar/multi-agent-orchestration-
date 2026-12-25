"""Gets the PC ready for the agents: installs Ollama, starts it, and downloads the model.

Nothing personal takes part: the only things that leave the PC are the requests for these two downloads.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from http.client import HTTPException
from pathlib import Path
from threading import Lock, Thread
from typing import Any, Protocol
from urllib.error import HTTPError
from urllib.request import Request

from pydantic import BaseModel, Field, ValidationError

from harness.llm.embed import _opener
from harness.llm.settings import LlmSettings

logger = logging.getLogger(__name__)

OLLAMA_PAGE = "https://ollama.com/download/windows"
_INSTALL_S = 30 * 60
_START_S = 90
_LOOK_AGAIN_S = 15
_SILENCE_S = 5 * 60
"""Ollama says nothing while it checks a large download."""


class Stage(StrEnum):
    CHECKING = "checking"
    NO_OLLAMA = "no_ollama"
    NOT_RUNNING = "not_running"
    NO_MODEL = "no_model"
    READY = "ready"


class SetupError(Exception):
    """The message is in our own words and is for the user."""


@dataclass(frozen=True)
class State:
    stage: Stage = Stage.CHECKING
    doing: str | None = None
    """What is happening now. None if nothing is."""
    percent: int | None = None
    problem: str | None = None


class Ollama(Protocol):
    def is_installed(self) -> bool: ...

    def install(self) -> None: ...

    def start(self) -> None: ...


class _Model(BaseModel):
    name: str
    remote_host: str = ""
    """Set if Ollama only passes the prompts on to another computer. Such a model does not count."""


class _Models(BaseModel):
    models: list[_Model] = Field(default_factory=list)


class _Step(BaseModel):
    status: str = ""
    error: str | None = None
    digest: str = ""
    total: int = 0
    completed: int = 0


class WindowsOllama:
    """Uses winget, which is part of Windows and compares the download with a known checksum."""

    def is_installed(self) -> bool:
        return self._app().exists() or _find("ollama") is not None

    @staticmethod
    def _app() -> Path:
        return Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama app.exe"

    def install(self) -> None:
        winget = _find("winget")
        if winget is None:
            raise SetupError(f"This Windows cannot install it for you. Get it from {OLLAMA_PAGE}")
        command = [winget, "install", "--id", "Ollama.Ollama", "--exact", "--source", "winget"]
        command += ["--silent", "--disable-interactivity"]
        command += ["--accept-package-agreements", "--accept-source-agreements"]
        try:
            done = subprocess.run(  # noqa: S603  (a fixed command)
                command,
                stdin=subprocess.DEVNULL,
                # Not a pipe: Ollama starts at the end, and would keep it open.
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=_INSTALL_S,
                creationflags=_no_window(),
            )
        except subprocess.TimeoutExpired:
            raise SetupError("Installing Ollama took too long. Try again") from None
        except OSError as error:
            raise SetupError(f"Ollama could not be installed: {type(error).__name__}") from None
        if done.returncode and not self.is_installed():
            code = f"{done.returncode & 0xFFFFFFFF:#x}"
            raise SetupError(
                f"Windows could not install Ollama (error {code}). Get it from {OLLAMA_PAGE}"
            )

    def start(self) -> None:
        app = self._app()
        found = _find("ollama")
        command = [str(app)] if app.exists() else [found, "serve"] if found else None
        if command is None:
            raise SetupError("Ollama is not installed")
        try:
            subprocess.Popen(  # noqa: S603  (Ollama itself)
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=_no_window(),
            )
        except OSError as error:
            raise SetupError(f"Ollama did not start: {type(error).__name__}") from None


def _find(program: str) -> str | None:
    """Not in the current folder, where Windows looks first and where anything could lie."""
    found = shutil.which(program)
    if found is None or Path(found).absolute().parent == Path.cwd():
        return None
    return found


def _no_window() -> int:
    if sys.platform == "win32":
        return subprocess.CREATE_NO_WINDOW
    return 0


class ModelSetup:
    """Knows what is missing, and gets it in the background when the user asks for it."""

    def __init__(
        self,
        settings: LlmSettings,
        ollama: Ollama | None = None,
        sleep: Callable[[float], None] = time.sleep,
        on_ready: Callable[[], None] = lambda: None,
    ) -> None:
        """`on_ready` is called when a model has just become ready."""
        self.model = settings.model.removeprefix("ollama_chat/")
        self._url = settings.api_base.rstrip("/")
        self._ollama = ollama or WindowsOllama()
        self._sleep = sleep
        self._on_ready = on_ready
        self._lock = Lock()
        self._busy = False
        self._looking = False
        self._looked_at = float("-inf")
        self.state = State()

    def look(self) -> State:
        """What is known now. Looks again in the background if that is old, because Windows needs seconds to
        find out that Ollama is not running."""
        with self._lock:
            old = time.monotonic() - self._looked_at > _LOOK_AGAIN_S
            if old and not self._busy and not self._looking:
                self._looking = True
                Thread(target=self.check, daemon=True).start()
            return self.state

    def check(self) -> State:
        """Look again now, unless something is being installed."""
        known = self.state
        stage = self._stage()
        with self._lock:
            self._looking, self._looked_at = False, time.monotonic()
            if self._busy or self.state is not known:  # what was found may be old already
                return self.state
            problem = None if stage is Stage.READY else self.state.problem
            self.state = State(stage, problem=problem)
        if stage is Stage.READY and known.stage not in (Stage.READY, Stage.CHECKING):
            self._on_ready()
        return self.state

    def begin(self, model: str | None = None) -> bool:
        """Do all that is missing, one step after the other, for this model from now on. A second call
        meanwhile does nothing and returns False."""
        with self._lock:
            if self._busy:
                return False
            if model:
                self.model = model
            self._busy = True
            self.state = State(self.state.stage, "Looking what is missing")
        Thread(target=self._run, daemon=True).start()
        return True

    def _run(self) -> None:
        problem = None
        try:
            self._get_all()
        except SetupError as error:
            problem = f"{error}."
        except Exception as error:
            logger.warning("setup failed: %s", type(error).__name__)
            problem = f"This did not work: {type(error).__name__}."
        stage = self._stage()
        with self._lock:
            self._busy = False
            self.state = State(stage, problem=None if stage is Stage.READY else problem)
        if stage is Stage.READY:
            self._on_ready()

    def _get_all(self) -> None:
        stage = self._stage()
        if stage is Stage.NO_OLLAMA:
            self._tell(stage, "Installing Ollama. This can take several minutes")
            self._ollama.install()
            stage = self._stage()
        if stage in (Stage.NOT_RUNNING, Stage.NO_OLLAMA):
            self._tell(Stage.NOT_RUNNING, "Starting Ollama")
            self._ollama.start()
            deadline = time.monotonic() + _START_S
            while (stage := self._stage()) in (Stage.NOT_RUNNING, Stage.NO_OLLAMA):
                if time.monotonic() > deadline:
                    raise SetupError("Ollama did not start. Restart the PC and try again")
                self._sleep(1)
        if stage is Stage.NO_MODEL:
            self._tell(stage, "Downloading the AI model")
            self._download()

    def _tell(self, stage: Stage, doing: str, percent: int | None = None) -> None:
        self.state = State(stage, doing, percent)

    def _stage(self) -> Stage:
        try:
            with _opener.open(f"{self._url}/api/tags", timeout=5) as response:
                found = _Models.model_validate_json(response.read())
        except (OSError, HTTPException, ValidationError):
            return Stage.NOT_RUNNING if self._ollama.is_installed() else Stage.NO_OLLAMA
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        return (
            Stage.READY
            if wanted in {m.name for m in found.models if not m.remote_host}
            else Stage.NO_MODEL
        )

    def _download(self) -> None:
        """Ollama goes on where it stopped if this is started again."""
        sizes: dict[str, tuple[int, int]] = {}
        try:
            for step in self._steps():
                if step.error and "newer version" in step.error:
                    raise SetupError(
                        f"The Ollama on this PC is too old for this model. Get the new one from {OLLAMA_PAGE}"
                    )
                if step.error is not None:  # Ollama's own text, so only a hint of ours is shown
                    raise SetupError(
                        "The model could not be downloaded. Check the internet connection and"
                        " the free space on the drive, and try again"
                    )
                if step.digest and step.total:
                    sizes[step.digest] = (step.completed, step.total)
                    done, total = (sum(column) for column in zip(*sizes.values(), strict=True))
                    doing = f"Downloading the AI model: {done / 1e9:.1f} of {total / 1e9:.1f} GB"
                    self._tell(Stage.NO_MODEL, doing, min(100, done * 100 // total))
        except HTTPError as error:
            raise SetupError(f"Ollama refused the download (HTTP {error.code})") from None
        except (OSError, HTTPException, ValidationError):
            raise SetupError("The download stopped. Try again: it goes on where it was") from None
        if self._stage() is not Stage.READY:
            raise SetupError("The download did not finish. Try again: it goes on where it was")

    def _steps(self) -> Iterator[_Step]:
        body: dict[str, Any] = {"model": self.model, "stream": True}
        # The address was checked by LlmSettings: this machine only.
        request = Request(  # noqa: S310
            f"{self._url}/api/pull", json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        with _opener.open(request, timeout=_SILENCE_S) as response:
            for line in response:
                if line.strip():
                    yield _Step.model_validate_json(line)
