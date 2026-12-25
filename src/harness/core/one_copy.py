"""Makes sure that the app runs only once, and passes a second start on to the copy that runs already.

Two named events in Windows do this. They hold no data, so the link with the key of the page is never written
down. Only programs of the same Windows session can reach them.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from enum import StrEnum
from threading import Thread
from typing import Protocol


class Ask(StrEnum):
    """What a second start can want from the copy that runs."""

    OPEN = "open"
    QUIT = "quit"


class Copies(Protocol):
    def is_first(self) -> bool: ...

    def is_running(self) -> bool: ...

    def ask(self, what: Ask) -> bool:
        """False if no copy is running."""
        ...

    def listen(self, on: Callable[[Ask], None]) -> None:
        """Calls `on` from another thread for each new request, until the program ends."""
        ...


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _ALREADY_EXISTS = 183
    _MAY_SIGNAL = 2  # EVENT_MODIFY_STATE
    _FOREVER = 0xFFFFFFFF

    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel.CreateEventW.argtypes = (
        wintypes.LPVOID,
        wintypes.BOOL,
        wintypes.BOOL,
        wintypes.LPCWSTR,
    )
    _kernel.CreateEventW.restype = wintypes.HANDLE
    _kernel.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    _kernel.OpenEventW.restype = wintypes.HANDLE
    _kernel.SetEvent.argtypes = (wintypes.HANDLE,)
    _kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    _kernel.WaitForMultipleObjects.argtypes = (
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.BOOL,
        wintypes.DWORD,
    )
    _kernel.WaitForMultipleObjects.restype = wintypes.DWORD

    class WindowsCopies:
        def __init__(self, name: str) -> None:
            self._name = name
            self._events: list[int] = []

        def _event(self, what: Ask) -> str:
            return f"Local\\{self._name}-{what}"

        def is_first(self) -> bool:
            """Windows keeps an event for as long as a program holds it, so a crash leaves nothing behind.
            The first of the events decides, so that two starts at the same moment cannot both lose."""
            for what in Ask:
                event = _kernel.CreateEventW(None, False, False, self._event(what))
                error = ctypes.get_last_error()
                if not event:
                    raise ctypes.WinError(error)
                if error == _ALREADY_EXISTS and not self._events:
                    _kernel.CloseHandle(event)
                    return False
                self._events.append(event)
            return True

        def is_running(self) -> bool:
            event = _kernel.OpenEventW(_MAY_SIGNAL, False, self._event(Ask.OPEN))
            if event:
                _kernel.CloseHandle(event)
            return bool(event)

        def ask(self, what: Ask) -> bool:
            event = _kernel.OpenEventW(_MAY_SIGNAL, False, self._event(what))
            if not event:
                return False
            try:
                return bool(_kernel.SetEvent(event))
            finally:
                _kernel.CloseHandle(event)

        def listen(self, on: Callable[[Ask], None]) -> None:
            asks = list(Ask)
            events = (wintypes.HANDLE * len(asks))(*self._events)

            def wait() -> None:
                while True:
                    number = _kernel.WaitForMultipleObjects(len(asks), events, False, _FOREVER)
                    if number >= len(asks):
                        return
                    on(asks[number])

            Thread(target=wait, daemon=True).start()

    def copies(name: str) -> Copies:
        return WindowsCopies(name)

else:

    class _OnlyCopy:
        """The app is for Windows. Elsewhere, only tests and developers start it."""

        def is_first(self) -> bool:
            return True

        def is_running(self) -> bool:
            return False

        def ask(self, what: Ask) -> bool:
            return False

        def listen(self, on: Callable[[Ask], None]) -> None:
            return

    def copies(name: str) -> Copies:
        return _OnlyCopy()
