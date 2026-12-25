"""What the desktop icon starts: the home page without a terminal window.

Imports the agents late, because that takes seconds: a second click on the icon must be noticed at once.
"""

from __future__ import annotations

import _thread
import argparse
import io
import os
import socket
import sys
import time
import webbrowser
from collections.abc import Callable, Sequence
from threading import Event

from harness.core.one_copy import Ask, Copies, copies

_ONLINE_HOST = "gmail.googleapis.com"  # asked for in any case, as soon as the page opens
_WAIT_FOR_INTERNET_S = 120
_LOOK_AGAIN_S = 2.0
_WAIT_FOR_END_S = 40
_MAX_SHOWN_CHARS = 1000


class _LastWords(io.TextIOBase):
    """Without a terminal, Python has no place for messages. Keeps the end of them for a message box."""

    def __init__(self) -> None:
        self.text = ""

    def write(self, text: str) -> int:
        self.text = (self.text + text)[-_MAX_SHOWN_CHARS:]
        return len(text)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m harness.start")
    parser.add_argument("--fake", action="store_true", help="made-up mail, messages and news")
    parser.add_argument(
        "--at-login", action="store_true", help="Windows starts this: wait for the internet first"
    )
    parser.add_argument("--quit", action="store_true", help="close the app if it is running")
    parser.add_argument(
        "--forget", action="store_true", help="delete all sign-ins, before the app is uninstalled"
    )
    args = parser.parse_args(argv)
    # Made-up data is another app, which can be open next to the real one.
    running = copies("local-harness-demo" if args.fake else "local-harness-home")
    if args.quit:
        return 0 if _quit(running) else 1
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115, PTH123
    if args.forget:
        from harness.cli import forget_sign_ins

        return 0 if forget_sign_ins() else 1
    if sys.stderr is not None:
        return _run(running, args.fake, args.at_login)
    sys.stderr = words = _LastWords()
    try:
        code = _run(running, args.fake, args.at_login)
    except Exception as error:  # its message could quote an email
        words.write(f"The app stopped: {type(error).__name__}")
        code = 1
    if code:
        _show(words.text.strip() or "The app could not start.")
    return code


def _run(running: Copies, fake: bool, at_login: bool) -> int:
    if not running.is_first():
        running.ask(Ask.OPEN)
        return 0
    hurry = Event()
    links: list[str] = []

    def on(what: Ask) -> None:
        if what is Ask.QUIT:
            _thread.interrupt_main()  # ends the server as Ctrl+C does
        elif links:
            webbrowser.open(links[0])
        else:  # the page opens as soon as it is there
            hurry.set()

    def opened(url: str) -> None:
        links.append(url)
        webbrowser.open(url)

    try:
        running.listen(on)  # first: the rest can take a while, and the user may want to quit
        if at_login:
            _wait_for_internet(hurry)
        from harness.cli import home_without_terminal

        return home_without_terminal(opened, fake=fake)
    except KeyboardInterrupt:
        return 0


def _quit(running: Copies, sleep: Callable[[float], None] = time.sleep) -> bool:
    """Waits until the app has ended, because the setup then replaces its files. False if it goes on."""
    running.ask(Ask.QUIT)
    deadline = time.monotonic() + _WAIT_FOR_END_S
    while running.is_running():
        if time.monotonic() > deadline:
            return False
        sleep(0.2)
    return True


def _wait_for_internet(hurry: Event, is_online: Callable[[], bool] | None = None) -> None:
    """Right after the start of Windows, Wi-Fi is often not there yet. The page opens in any case, and at
    once if the user clicks the icon."""
    deadline = time.monotonic() + _WAIT_FOR_INTERNET_S
    while not (is_online or _is_online)() and time.monotonic() < deadline:
        if hurry.wait(_LOOK_AGAIN_S):
            return


def _is_online() -> bool:
    try:
        socket.getaddrinfo(_ONLINE_HOST, 443)
    except OSError:
        return False
    return True


def _show(text: str) -> None:
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "My day", 0x10)  # an error sign and OK


if __name__ == "__main__":
    sys.exit(main())
