"""The choice "Open when Windows starts": one value in the part of the registry that belongs to the user.

Windows lists it under Settings, Apps, Startup, where the user can switch it off as well.
"""

from __future__ import annotations

import sys
from pathlib import Path

NAME = "My day"
"""The name in the list of Windows. The installer in packaging/windows removes it, so it has it too."""


class StartupError(Exception):
    """The choice could not be saved. The message is for the user."""


def start_command(executable: Path | None = None) -> str:
    """Starts the app without a terminal window. `-I` keeps Python from loading modules of other folders."""
    python = Path(sys.executable) if executable is None else executable
    silent = python.with_name("pythonw.exe")
    return f'"{silent if silent.exists() else python}" -I -m harness.start --at-login'


if sys.platform == "win32":
    import winreg

    _RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"
    # Here Windows keeps what the user switched off in its own settings. An odd first byte means off.
    _SWITCHED_OFF = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"

    def can_start_with_windows() -> bool:
        return True

    def starts_with_windows(name: str = NAME) -> bool:
        try:
            if _read(_RUN, name) is None:
                return False
            approved = _read(_SWITCHED_OFF, name)
        except OSError:
            return False
        return not (isinstance(approved, bytes) and approved and approved[0] % 2)

    def set_start_with_windows(on: bool, name: str = NAME) -> None:
        try:
            # Also when it is switched on: else a "no" in the Windows settings would win.
            _delete(_SWITCHED_OFF, name)
            if on:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN) as key:
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, start_command())
            else:
                _delete(_RUN, name)
        except OSError as error:
            raise StartupError(
                f"Windows did not save this choice (error {error.winerror})"
            ) from None

    def _read(path: str, name: str) -> object:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
                value: object = winreg.QueryValueEx(key, name)[0]
                return value
        except FileNotFoundError:
            return None

    def _delete(path: str, name: str) -> None:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path, access=winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except FileNotFoundError:
            pass

else:

    def can_start_with_windows() -> bool:
        return False

    def starts_with_windows(name: str = NAME) -> bool:
        return False

    def set_start_with_windows(on: bool, name: str = NAME) -> None:
        raise StartupError("This works on Windows only")
