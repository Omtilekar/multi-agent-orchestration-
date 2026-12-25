"""Keeps the Gmail sign-in in Windows Credential Manager, encrypted for the Windows user."""

from __future__ import annotations

from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from harness.connectors.credential_manager import (
    CredentialManagerError,
    delete_entry,
    read_entry,
    write_entry,
)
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
        try:
            blob = read_entry(self._entry)
        except CredentialManagerError as error:
            raise CredentialStoreError(str(error)) from None
        if blob is None:
            return None
        try:
            return SignIn.model_validate_json(blob)
        except ValidationError:  # written by another version: sign in again
            return None

    def save(self, sign_in: SignIn) -> None:
        try:
            write_entry(self._entry, sign_in.model_dump_json().encode(), user="gmail")
        except CredentialManagerError as error:
            raise CredentialStoreError(str(error)) from None

    def delete(self) -> None:
        try:
            delete_entry(self._entry)
        except CredentialManagerError as error:
            raise CredentialStoreError(str(error)) from None
