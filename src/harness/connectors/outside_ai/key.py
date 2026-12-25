"""Keeps the API key in Windows Credential Manager. Without a key there, outside AI is off."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from harness.connectors.credential_manager import (
    CredentialManagerError,
    delete_entry,
    read_entry,
    write_entry,
)

ENTRY = "local-harness/outside-ai"
"""Its name in Credential Manager."""


class Connected(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)

    provider: str
    model: str
    key: str = Field(min_length=1, repr=False)


class KeyStore(Protocol):
    def load(self) -> Connected | None: ...

    def save(self, connected: Connected) -> None: ...

    def delete(self) -> None:
        """Deleting what is not there is fine."""
        ...


class WindowsKeyStore:
    """Raises `CredentialManagerError`, whose message never holds a key."""

    def __init__(self, entry: str = ENTRY) -> None:
        self._entry = entry

    def load(self) -> Connected | None:
        blob = read_entry(self._entry)
        try:
            return Connected.model_validate_json(blob) if blob else None
        except ValidationError:  # written by another version: connect again
            return None

    def save(self, connected: Connected) -> None:
        write_entry(self._entry, connected.model_dump_json().encode(), user=connected.provider)

    def delete(self) -> None:
        delete_entry(self._entry)


class MemoryKeyStore:
    """For `--fake` and tests."""

    def __init__(self) -> None:
        self._connected: Connected | None = None

    def load(self) -> Connected | None:
        return self._connected

    def save(self, connected: Connected) -> None:
        self._connected = connected

    def delete(self) -> None:
        self._connected = None


__all__ = ["Connected", "CredentialManagerError", "KeyStore", "MemoryKeyStore", "WindowsKeyStore"]
