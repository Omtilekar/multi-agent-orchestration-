"""The parts of the home page for people without a terminal: the AI, the start with Windows, and quitting."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import cast

import pytest

from harness.api.home import Desk, Home
from harness.api.home.profile import Startup
from harness.core.hardware import Pc
from harness.core.windows_start import StartupError
from harness.llm.setup import ModelSetup, Stage, State
from harness.schemas import HomeSettings, TechnicalSettings


class QuietDesk:
    """Nothing to show, and nothing to fetch."""

    settings = HomeSettings(name="Om", cards=())
    feedback = ()
    notes = SimpleNamespace(on=True, all=list)
    updated_at = None
    outside = None
    accounts: dict[str, object] = {}  # noqa: RUF012

    technical = TechnicalSettings()
    database = None

    def __getattr__(self, name: str) -> object:
        class Empty:
            value = problem = None
            busy = False

        return Empty() if name != "update_if_due" else lambda: None


class FakeSetup:
    model = "bonsai-2:9b"

    def __init__(self) -> None:
        self.state = State(Stage.NO_OLLAMA)

    def look(self) -> State:
        return self.state

    def begin(self, model: str | None = None) -> bool:
        self.model = model or self.model
        self.state = State(Stage.NO_MODEL, "Downloading the AI model: 1.0 of 4.0 GB", 25)
        return True


@pytest.fixture(autouse=True)
def no_records(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("harness.api.home.app.stopped_or_none", lambda database: [])


def make(**parts: object) -> tuple[Home, FakeSetup]:
    ai = FakeSetup()
    home = Home(cast(Desk, QuietDesk()), ai=cast(ModelSetup, ai), **parts)  # type: ignore[arg-type]
    return home, ai


def text(home: Home, path: str) -> str:
    response = home.get(path)
    assert response.status == 200
    return str(response.body)


def test_the_page_installs_the_ai_and_shows_how_far_it_is() -> None:
    home, ai = make()
    assert "not installed yet" in text(home, "/") and 'href="/ai"' in text(home, "/")
    page = text(home, "/ai")
    assert "Install the AI" in page and "license" in page and 'http-equiv="refresh"' not in page
    assert home.takes("/ai") and home.post("/ai", {}).location == "/ai"
    page = text(home, "/ai")
    assert "1.0 of 4.0 GB" in page and 'value="25"' in page and 'http-equiv="refresh"' in page
    assert "being installed" in text(home, "/")
    ai.state = State(Stage.NO_MODEL, problem="The download stopped.")
    page = text(home, "/ai")
    assert "The download stopped." in page and "Download the model" in page
    ai.state = State(Stage.READY)
    assert "The AI is ready" in text(home, "/ai") and "/ai" not in text(home, "/")


def test_the_page_suggests_a_model_that_fits_the_pc() -> None:
    saved: list[str] = []
    pc = Pc(ram_gb=16, graphics_gb=0)
    home, ai = make(pc=pc, save_model=saved.append)
    page = text(home, "/ai")
    assert "16 GB of memory" in page and "answers take longer" in page
    checked = re.findall(r'value="([^"]*)" checked', page)
    assert checked == ["bonsai-2:4b"] and page.count("Fits this PC") == 1
    assert home.post("/ai", {"model": "evil:cloud"}).status == 400 and not saved
    assert home.post("/ai", {"model": "bonsai-2:4b"}).location == "/ai"
    assert saved == ["bonsai-2:4b"] == [ai.model]
    ai.state = State(Stage.READY)
    page = text(home, "/ai")
    assert "the Light model, bonsai-2:4b" in page and "Use another model" in page
    ai.model = "own:7b"
    assert "Your own" in text(home, "/ai")


def test_the_profile_page_switches_the_start_with_windows() -> None:
    on = [False]
    home, _ = make(startup=Startup(lambda: on[0], lambda value: on.__setitem__(0, value)))
    assert "does not open when Windows starts" in text(home, "/profile")
    assert home.takes("/profile/startup")
    assert home.post("/profile/startup", {"on": "on"}).location == "/profile"
    assert on[0] and "My day opens when Windows starts" in text(home, "/profile")
    home.post("/profile/startup", {})
    assert not on[0]


def test_a_choice_that_windows_refuses_is_explained() -> None:
    def refuse(on: bool) -> None:
        raise StartupError("Windows did not save this choice (error 5)")

    home, _ = make(startup=Startup(lambda: False, refuse))
    response = home.post("/profile/startup", {"on": "on"})
    assert response.status == 500 and "(error 5)" in str(response.body)


def test_quitting_says_goodbye_first() -> None:
    closed: list[bool] = []
    home, _ = make(close=lambda: closed.append(True))
    assert "Quit My day" in text(home, "/profile")
    response = home.post("/quit", {})
    assert closed and response.status == 200 and "My day is closed" in str(response.body)
    home, _ = make()
    assert "Quit My day" not in text(home, "/profile") and home.post("/quit", {}).status == 404
