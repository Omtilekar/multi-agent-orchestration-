"""What the PC has for running an AI model: the memory of its graphics card, and its own."""

from __future__ import annotations

import logging
import sys
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pc:
    """Whole GB. None is not known, and 0 is no graphics card with memory of its own."""

    ram_gb: int | None = None
    graphics_gb: int | None = None
    graphics_name: str = ""


if sys.platform == "win32":
    import ctypes
    import winreg
    from ctypes import wintypes

    # Windows has a numbered folder here for each graphics card, also for the one inside the processor.
    _CARDS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    _MEMORY = "HardwareInformation.qwMemorySize"
    _GB = 1024**3

    class _MemoryStatus(ctypes.Structure):
        _fields_ = (
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        )

    def look_at_pc() -> Pc:
        """The card with the most memory. Never fails: the page then asks the user to choose."""
        size, name = 0, ""
        try:
            for card_size, card_name in _cards():
                if card_size > size:
                    size, name = card_size, card_name
            graphics: int | None = round(size / _GB)
        except OSError as error:
            logger.warning("graphics card not read: %s", type(error).__name__)
            graphics = None
        return Pc(_ram_gb(), graphics, name if graphics else "")

    def _ram_gb() -> int | None:
        status = _MemoryStatus(dwLength=ctypes.sizeof(_MemoryStatus))
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            return None
        return round(int(status.ullTotalPhys) / _GB)

    def _cards() -> list[tuple[int, str]]:
        found = []
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, _CARDS) as cards:
            for number in range(winreg.QueryInfoKey(cards)[0]):
                try:
                    with winreg.OpenKey(cards, winreg.EnumKey(cards, number)) as card:
                        size = winreg.QueryValueEx(card, _MEMORY)[0]
                        name = winreg.QueryValueEx(card, "DriverDesc")[0]
                except OSError:  # a folder of another kind, or one that only administrators read
                    continue
                if isinstance(size, int):
                    found.append((size, str(name)))
        return found

else:

    def look_at_pc() -> Pc:
        return Pc()
