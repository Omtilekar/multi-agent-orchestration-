"""Windows Credential Manager, which keeps secrets encrypted for the Windows user."""

from __future__ import annotations

import sys


class CredentialManagerError(Exception):
    """The message holds an error number and never a secret."""


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    _GENERIC = 1
    _THIS_COMPUTER = 2  # not "enterprise", which would copy the entry to other computers
    _NOT_FOUND = 1168

    class _Credential(ctypes.Structure):
        _fields_ = (
            ("Flags", wintypes.DWORD),
            ("Type", wintypes.DWORD),
            ("TargetName", wintypes.LPWSTR),
            ("Comment", wintypes.LPWSTR),
            ("LastWritten", wintypes.FILETIME),
            ("CredentialBlobSize", wintypes.DWORD),
            ("CredentialBlob", ctypes.POINTER(ctypes.c_char)),
            ("Persist", wintypes.DWORD),
            ("AttributeCount", wintypes.DWORD),
            ("Attributes", ctypes.c_void_p),
            ("TargetAlias", wintypes.LPWSTR),
            ("UserName", wintypes.LPWSTR),
        )

    _api = ctypes.WinDLL("advapi32", use_last_error=True)
    _api.CredReadW.argtypes = (
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.POINTER(_Credential)),
    )
    _api.CredWriteW.argtypes = (ctypes.POINTER(_Credential), wintypes.DWORD)
    _api.CredDeleteW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
    _api.CredFree.argtypes = (ctypes.c_void_p,)
    _api.CredFree.restype = None

    def _problem() -> CredentialManagerError:
        return CredentialManagerError(
            f"Windows Credential Manager failed (error {ctypes.get_last_error()})"
        )

    def read_entry(entry: str) -> bytes | None:
        found = ctypes.POINTER(_Credential)()
        if not _api.CredReadW(entry, _GENERIC, 0, ctypes.byref(found)):
            if ctypes.get_last_error() == _NOT_FOUND:
                return None
            raise _problem()
        try:
            credential = found.contents
            return ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize)
        finally:
            _api.CredFree(found)

    def write_entry(entry: str, blob: bytes, user: str) -> None:
        credential = _Credential(
            Type=_GENERIC,
            TargetName=entry,
            CredentialBlobSize=len(blob),
            CredentialBlob=ctypes.create_string_buffer(blob, len(blob)),
            Persist=_THIS_COMPUTER,
            UserName=user,
        )
        if not _api.CredWriteW(ctypes.byref(credential), 0):
            raise _problem()

    def delete_entry(entry: str) -> None:
        if not _api.CredDeleteW(entry, _GENERIC, 0) and ctypes.get_last_error() != _NOT_FOUND:
            raise _problem()

else:

    def _unsupported() -> CredentialManagerError:
        return CredentialManagerError("Signing in works on Windows only. Use --fake here")

    def read_entry(entry: str) -> bytes | None:
        raise _unsupported()

    def write_entry(entry: str, blob: bytes, user: str) -> None:
        raise _unsupported()

    def delete_entry(entry: str) -> None:
        raise _unsupported()
