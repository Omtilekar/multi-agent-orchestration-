"""Puts text on the Windows clipboard, and keeps it out of the clipboard history and its cloud copy."""

from __future__ import annotations

import sys


class ClipboardError(Exception):
    pass


if sys.platform == "win32":
    import ctypes
    import time
    from ctypes import wintypes

    _TEXT = 13  # CF_UNICODETEXT
    _MOVABLE = 2
    # Windows and clipboard managers look for these. Without them, a clipboard that syncs would copy the
    # draft to Microsoft's servers.
    _KEEP_OUT = (
        "ExcludeClipboardContentFromMonitorProcessing",
        "CanIncludeInClipboardHistory",
        "CanUploadToCloudClipboard",
    )

    _user = ctypes.WinDLL("user32", use_last_error=True)
    _kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _user.CreateWindowExW.argtypes = (
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    )
    _user.CreateWindowExW.restype = wintypes.HWND
    _user.DestroyWindow.argtypes = (wintypes.HWND,)
    _user.OpenClipboard.argtypes = (wintypes.HWND,)
    _user.RegisterClipboardFormatW.argtypes = (wintypes.LPCWSTR,)
    _user.RegisterClipboardFormatW.restype = wintypes.UINT
    _user.SetClipboardData.argtypes = (wintypes.UINT, wintypes.HANDLE)
    _user.SetClipboardData.restype = wintypes.HANDLE
    _kernel.GlobalAlloc.argtypes = (wintypes.UINT, ctypes.c_size_t)
    _kernel.GlobalAlloc.restype = wintypes.HGLOBAL
    _kernel.GlobalLock.argtypes = (wintypes.HGLOBAL,)
    _kernel.GlobalLock.restype = wintypes.LPVOID
    _kernel.GlobalUnlock.argtypes = (wintypes.HGLOBAL,)
    _kernel.GlobalFree.argtypes = (wintypes.HGLOBAL,)

    def can_copy() -> bool:
        return True

    def copy(text: str) -> None:
        # Windows wants a window as the owner. This one is never shown.
        window = _user.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
        if not window:
            raise _problem()
        try:
            _open(window)
            try:
                if not _user.EmptyClipboard():
                    raise _problem()
                for name in _KEEP_OUT:  # first, so the text is never there without them
                    _put(_user.RegisterClipboardFormatW(name), bytes(4))
                _put(_TEXT, "\r\n".join(text.splitlines()).encode("utf-16-le") + bytes(2))
            finally:
                _user.CloseClipboard()
        finally:
            _user.DestroyWindow(window)

    def _open(window: int) -> None:
        for _ in range(20):  # another program may be using it for a moment
            if _user.OpenClipboard(window):
                return
            time.sleep(0.05)
        raise _problem()

    def _put(kind: int, data: bytes) -> None:
        memory = _kernel.GlobalAlloc(_MOVABLE, len(data))
        if not memory:
            raise _problem()
        address = _kernel.GlobalLock(memory)
        if not address:
            _kernel.GlobalFree(memory)
            raise _problem()
        ctypes.memmove(address, data, len(data))
        _kernel.GlobalUnlock(memory)
        if not _user.SetClipboardData(kind, memory):  # else the memory belongs to Windows now
            _kernel.GlobalFree(memory)
            raise _problem()

    def _problem() -> ClipboardError:
        return ClipboardError(f"the Windows clipboard failed (error {ctypes.get_last_error()})")

else:

    def can_copy() -> bool:
        return False

    def copy(text: str) -> None:
        raise ClipboardError("copying works on Windows only")
