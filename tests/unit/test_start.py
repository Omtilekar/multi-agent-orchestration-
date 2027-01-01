"""The desktop icon: one copy at a time, no terminal, and the choice to start with Windows."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import pytest

from harness import cli, start
from harness.connectors.gmail.credentials import SignIn
from harness.connectors.outside_ai import Connected, MemoryKeyStore
from harness.core.one_copy import Ask, copies
from harness.core.windows_start import (
    StartupError,
    can_start_with_windows,
    set_start_with_windows,
    start_command,
    starts_with_windows,
)

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")


class Running:
    """Stands for the events in Windows."""

    def __init__(self, first: bool) -> None:
        self.first = first
        self.still_running = False
        self.asked: list[Ask] = []
        self.on: Callable[[Ask], None] | None = None

    def is_first(self) -> bool:
        return self.first

    def is_running(self) -> bool:
        return self.still_running

    def ask(self, what: Ask) -> bool:
        self.asked.append(what)
        return True

    def listen(self, on: Callable[[Ask], None]) -> None:
        self.on = on


@pytest.fixture
def browser(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    opened: list[str] = []
    monkeypatch.setattr(start.webbrowser, "open", opened.append)
    return opened


def test_the_first_start_opens_the_page_and_then_listens(
    monkeypatch: pytest.MonkeyPatch, browser: list[str]
) -> None:
    running, stopped = Running(first=True), list[bool]()
    monkeypatch.setattr(start, "copies", lambda name: running)
    monkeypatch.setattr(start._thread, "interrupt_main", lambda: stopped.append(True))

    def home(opened: Callable[[str], None], *, fake: bool) -> int:
        assert fake
        opened("http://127.1.2.3:4/open/key")
        return 0

    monkeypatch.setattr(cli, "home_without_terminal", home)
    assert start.main(["--fake"]) == 0
    assert len(browser) == 1 and running.on
    running.on(Ask.OPEN)
    assert browser[0] == browser[1] and not stopped
    running.on(Ask.QUIT)
    assert stopped


def test_a_second_start_only_wakes_the_first(
    monkeypatch: pytest.MonkeyPatch, browser: list[str]
) -> None:
    running = Running(first=False)
    monkeypatch.setattr(start, "copies", lambda name: running)
    assert start.main([]) == 0
    assert start.main(["--quit"]) == 0
    assert running.asked == [Ask.OPEN, Ask.QUIT] and not browser


def test_without_a_terminal_a_problem_is_shown_in_a_box(monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[str] = []
    monkeypatch.setattr(start, "copies", lambda name: Running(first=True))
    monkeypatch.setattr(start, "_show", shown.append)

    def broken(opened: object, *, fake: bool) -> int:
        return cli._fail("Settings problem: HARNESS_MODEL is not set")

    def crash(opened: object, *, fake: bool) -> int:
        raise ValueError("a secret subject")

    for home in (broken, crash):
        monkeypatch.setattr(cli, "home_without_terminal", home)
        monkeypatch.setattr(sys, "stdout", None)
        monkeypatch.setattr(sys, "stderr", None)
        assert start.main([]) == 1
    assert shown == [
        "Settings problem: HARNESS_MODEL is not set",
        "The app stopped: ValueError",
    ]


def test_after_the_login_it_waits_for_the_internet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(start, "_LOOK_AGAIN_S", 0.001)
    answers, hurry = [False, False, True], Event()
    start._wait_for_internet(hurry, lambda: answers.pop(0))
    assert not answers
    hurry.set()  # a click on the icon
    start._wait_for_internet(hurry, lambda: False)
    monkeypatch.setattr(start, "_WAIT_FOR_INTERNET_S", 0)
    start._wait_for_internet(Event(), lambda: False)  # gives up: the page says what is wrong


def test_it_can_be_closed_while_it_still_starts(
    monkeypatch: pytest.MonkeyPatch, browser: list[str]
) -> None:
    running = Running(first=True)
    monkeypatch.setattr(start, "copies", lambda name: running)

    def quit_meanwhile(hurry: Event) -> None:
        assert running.on
        running.on(Ask.OPEN)
        assert hurry.is_set() and not browser
        raise KeyboardInterrupt

    monkeypatch.setattr(start, "_wait_for_internet", quit_meanwhile)
    assert start.main(["--at-login"]) == 0 and not browser


def test_quitting_says_whether_the_app_has_ended(monkeypatch: pytest.MonkeyPatch) -> None:
    running = Running(first=False)
    monkeypatch.setattr(start, "copies", lambda name: running)
    assert start.main(["--quit"]) == 0
    running.still_running = True
    monkeypatch.setattr(start, "_WAIT_FOR_END_S", 0)
    assert start.main(["--quit"]) == 1


def test_forgetting_goes_on_when_one_sign_out_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    done: list[str] = []
    saved: str | None = "a token"

    def fails(store: object) -> bool:
        raise RuntimeError("not one of ours")

    class Store:
        def load(self) -> str | None:
            return saved

        def delete(self) -> None:
            done.append("github")

    class Empty:
        def load(self) -> None:
            return None

        def delete(self) -> None:
            done.append("calendar")

    monkeypatch.setattr(cli, "calendar_store", Empty)
    monkeypatch.setattr(
        cli,
        "sending_store",
        lambda: SimpleNamespace(load=lambda: None, delete=lambda: done.append("sending")),
    )
    monkeypatch.setattr(cli, "WindowsSignInStore", Empty)
    monkeypatch.setattr(cli, "log_out", fails)
    monkeypatch.setattr(cli, "log_out_of_slack", lambda store: not done.append("slack"))
    monkeypatch.setattr(cli, "WindowsTokenStore", Store)
    keys = MemoryKeyStore()
    keys.save(Connected(provider="openai", model="m", key="a key"))
    monkeypatch.setattr(cli, "WindowsKeyStore", lambda: keys)
    monkeypatch.setattr(cli, "stop_daily", lambda: done.append("daily"))
    assert start.main(["--forget"]) == 1
    assert done == ["sending", "calendar", "slack", "github", "daily"] and keys.load() is None
    monkeypatch.setattr(cli, "log_out", lambda store: True)
    assert start.main(["--forget"]) == 1, "the token has to be deleted at GitHub"
    saved = None
    assert start.main(["--forget"]) == 0


@pytest.mark.parametrize(("app", "all_ended"), [("id-1", True), ("id-2", False)])
def test_google_is_told_once_for_all_its_sign_ins(
    app: str, all_ended: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Store:
        def __init__(self, client_id: str) -> None:
            self.saved: SignIn | None = SignIn(
                client_id=client_id,
                client_secret="hush",  # noqa: S106
                refresh_token="refresh-1",  # noqa: S106
            )

        def load(self) -> SignIn | None:
            return self.saved

        def delete(self) -> None:
            self.saved = None

    class NoToken:
        def load(self) -> None: ...
        def delete(self) -> None: ...

    calendar, sending, gmail = Store(app), Store(app), Store("id-1")
    told: list[Store] = []

    def log_out(store: Store) -> bool:
        assert calendar.saved is None and sending.saved is None, "the others go first"
        store.delete()
        told.append(store)
        return True

    monkeypatch.setattr(cli, "calendar_store", lambda: calendar)
    monkeypatch.setattr(cli, "sending_store", lambda: sending)
    monkeypatch.setattr(cli, "WindowsSignInStore", lambda: gmail)
    monkeypatch.setattr(cli, "log_out", log_out)
    monkeypatch.setattr(cli, "log_out_of_slack", lambda store: True)
    monkeypatch.setattr(cli, "WindowsTokenStore", NoToken)
    monkeypatch.setattr(cli, "WindowsKeyStore", MemoryKeyStore)
    monkeypatch.setattr(cli, "stop_daily", lambda: None)
    assert cli.forget_sign_ins() is all_ended
    assert calendar.saved is None and sending.saved is None and gmail.saved is None
    assert told == [gmail]


def test_the_command_runs_without_a_window_if_it_can(tmp_path: Path) -> None:
    python = tmp_path / "my folder" / "python.exe"
    python.parent.mkdir()
    assert start_command(python) == f'"{python}" -I -m harness.start --at-login'
    silent = python.with_name("pythonw.exe")
    silent.touch()
    assert start_command(python) == f'"{silent}" -I -m harness.start --at-login'


@windows_only
def test_windows_events_reach_the_first_copy() -> None:
    from queue import Queue

    name = f"harness-test-{uuid4().hex}"
    first, second = copies(name), copies(name)
    assert not second.ask(Ask.OPEN), "nobody is there yet"
    assert first.is_first() and not second.is_first()
    assert second.ask(Ask.OPEN)
    heard: Queue[Ask] = Queue()
    first.listen(heard.put)
    assert heard.get(timeout=5) is Ask.OPEN, "a click during the start is not lost"
    assert second.is_running()
    for what in (Ask.QUIT, Ask.OPEN):
        assert second.ask(what)
        assert heard.get(timeout=5) is what


@windows_only
def test_windows_keeps_the_choice_to_start_with_it() -> None:
    import winreg

    from harness.core import windows_start

    name = f"harness test {uuid4().hex}"
    assert can_start_with_windows() and not starts_with_windows(name)
    try:
        set_start_with_windows(True, name)
        assert starts_with_windows(name)
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, windows_start._SWITCHED_OFF) as key:
            winreg.SetValueEx(key, name, 0, winreg.REG_BINARY, bytes([3] + [0] * 11))
        assert not starts_with_windows(name), "switched off in the settings of Windows"
        set_start_with_windows(True, name)
        assert starts_with_windows(name)
    finally:
        set_start_with_windows(False, name)
    assert not starts_with_windows(name)
    set_start_with_windows(False, name)  # fine if there is nothing


@pytest.mark.skipif(sys.platform == "win32", reason="Windows can do it")
def test_other_systems_say_that_they_cannot() -> None:
    assert not can_start_with_windows() and not starts_with_windows()
    with pytest.raises(StartupError, match="Windows only"):
        set_start_with_windows(True)
