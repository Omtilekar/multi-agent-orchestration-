"""Keeps the Gmail sign-in in Windows Credential Manager, encrypted for the Windows user."""

from __future__ import annotations

import sys
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from harness.connectors.gmail.inbox import InboxError

ENTRY = "local-harness/gmail"
"""Its name in Credential Manager. A second account would get its own name."""


class CredentialStoreError(InboxError):
    pass


class SignIn(BaseModel):
    """All that is needed to read mail again without asking the user."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    client_id: str = Field(min_length=1)
    client_secret: str = Field(min_length=1, repr=False)
    refresh_token: str = Field(min_length=1, repr=False)


class SignInStore(Protocol):
    def load(self) -> SignIn | None: ...

    def save(self, sign_in: SignIn) -> None: ...

    def delete(self) -> None:
        """Deleting what is not there is fine."""
        ...


class WindowsSignInStore:
    def __init__(self, entry: str = ENTRY) -> None:
        self._entry = entry

    def load(self) -> SignIn | None:
        blob = _read(self._entry)
        if blob is None:
            return None
        try:
            return SignIn.model_validate_json(blob)
        except ValidationError:  # written by another version: sign in again
            return None

    def save(self, sign_in: SignIn) -> None:
        _write(self._entry, sign_in.model_dump_json().encode())

    def delete(self) -> None:
        _delete(self._entry)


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

    def _problem() -> CredentialStoreError:
        return CredentialStoreError(
            f"Windows Credential Manager failed (error {ctypes.get_last_error()})"
        )

    def _read(entry: str) -> bytes | None:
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

    def _write(entry: str, blob: bytes) -> None:
        credential = _Credential(
            Type=_GENERIC,
            TargetName=entry,
            CredentialBlobSize=len(blob),
            CredentialBlob=ctypes.create_string_buffer(blob, len(blob)),
            Persist=_THIS_COMPUTER,
            UserName="gmail",
        )
        if not _api.CredWriteW(ctypes.byref(credential), 0):
            raise _problem()

    def _delete(entry: str) -> None:
        if not _api.CredDeleteW(entry, _GENERIC, 0) and ctypes.get_last_error() != _NOT_FOUND:
            raise _problem()

else:

    def _unsupported() -> CredentialStoreError:
        return CredentialStoreError("Real Gmail works on Windows only. Use --fake here")

    def _read(entry: str) -> bytes | None:
        raise _unsupported()

    def _write(entry: str, blob: bytes) -> None:
        raise _unsupported()

    def _delete(entry: str) -> None:
        raise _unsupported()
