"""The user's real Gmail inbox, read through the Gmail API."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel, ConfigDict, ValidationError

from harness.connectors.gmail.auth import AccessToken
from harness.connectors.gmail.google import (
    GmailAnswerUnreadableError,
    NotFoundError,
    Send,
    describe,
    get_json,
    send,
)
from harness.connectors.gmail.message import ADVERTS_LABEL, GmailMessage
from harness.schemas import Email, FoundEmails

MAX_LOADED = 50
"""Emails read per search. More would rarely fit the model's context, and Gmail limits the rate."""
_MAX_LISTED = 500  # the most that Gmail lists at once
MAX_ARCHIVE = 20_000
"""Emails in the search index."""
_PARALLEL = 5


class _Listed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)

    id: str


class _ListPage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)

    messages: list[_Listed] = []
    nextPageToken: str = ""  # noqa: N815  (Google's name)


@dataclass(frozen=True)
class _Unreadable:
    id: str


class GmailInbox:
    """Make a new one for each run: it keeps the emails it has read, in memory only."""

    def __init__(self, token: AccessToken, send: Send = send) -> None:
        self._token = token
        self._send = send
        self._read: dict[str, Email] = {}
        self.problems: Counter[str] = Counter()
        """Why emails could not be read, without any of their text."""

    def search(self, words: Sequence[str], since: datetime, unread_only: bool) -> FoundEmails:
        ids = self._list(words, since, unread_only)
        adverts: set[str] = set()
        if len(ids) > MAX_LOADED:  # so that adverts do not take the place of other mail
            adverts = set(self._list(words, since, unread_only, ADVERTS_LABEL))
            ids.sort(key=adverts.__contains__)  # keeps the newest first in both groups
        with ThreadPoolExecutor(_PARALLEL) as pool:
            results = list(pool.map(self._get, ids[:MAX_LOADED]))
        unreadable = [result.id for result in results if isinstance(result, _Unreadable)]
        emails = [result for result in results if isinstance(result, Email)]
        if unreadable and not emails:  # not one odd email, but a change at Google
            raise GmailAnswerUnreadableError(next(iter(self.problems)))
        emails = [email for email in emails if email.received_at >= since]
        emails.sort(key=lambda email: email.received_at, reverse=True)
        missed = unreadable + ids[MAX_LOADED:]
        return FoundEmails(
            emails=emails,
            not_loaded=[email_id for email_id in missed if email_id not in adverts],
            adverts_not_loaded=[email_id for email_id in missed if email_id in adverts],
        )

    def ids(self, since: datetime) -> list[str]:
        """Also archived and sent mail. Gmail leaves out spam and the trash by itself."""
        found: list[str] = []
        page_token = ""
        while len(found) < MAX_ARCHIVE:
            params = {
                "q": f"-category:promotions -in:drafts -in:chats {gmail_query([], since)}",
                "maxResults": _MAX_LISTED,
                "fields": "messages/id,nextPageToken,resultSizeEstimate",
                **({"pageToken": page_token} if page_token else {}),
            }
            page = _parse_list(get_json(self._send, self._token.get(), "messages", params))
            found += [message.id for message in page.messages]
            page_token = page.nextPageToken
            if not page_token:
                break
        return found[:MAX_ARCHIVE]

    def load(self, ids: Sequence[str]) -> list[Email]:
        """Not kept in memory, because it can be a year of mail."""
        with ThreadPoolExecutor(_PARALLEL) as pool:
            return [email for email in pool.map(self._fetch, ids) if isinstance(email, Email)]

    def _list(
        self, words: Sequence[str], since: datetime, unread_only: bool, *labels: str
    ) -> list[str]:
        params = {
            "labelIds": ["INBOX", *(["UNREAD"] if unread_only else []), *labels],
            "q": gmail_query(words, since),
            "maxResults": _MAX_LISTED,
            # The second one is always there: without it, no match could mean an empty answer.
            "fields": "messages/id,resultSizeEstimate",
        }
        page = _parse_list(get_json(self._send, self._token.get(), "messages", params))
        return [message.id for message in page.messages]

    def _get(self, email_id: str) -> Email | _Unreadable | None:
        """None if the email was deleted in the meantime."""
        if email_id not in self._read:
            email = self._fetch(email_id)
            if not isinstance(email, Email):
                return email
            self._read[email_id] = email
        return self._read[email_id]

    def _fetch(self, email_id: str) -> Email | _Unreadable | None:
        params = {"format": "full", "fields": "id,threadId,internalDate,labelIds,snippet,payload"}
        try:
            answer = get_json(self._send, self._token.get(), f"messages/{email_id}", params)
        except NotFoundError:
            return None
        try:
            return GmailMessage.model_validate_json(answer).to_email()
        except Exception as error:  # a broken email must not hide the others
            self.problems[f"email, {describe(error)}"] += 1
            return _Unreadable(email_id)


def _parse_list(answer: bytes) -> _ListPage:
    if not answer.strip():
        return _ListPage()
    try:
        return _ListPage.model_validate_json(answer)
    except ValidationError as error:
        raise GmailAnswerUnreadableError(f"list, {describe(error)}") from None


def gmail_query(words: Sequence[str], since: datetime) -> str:
    """Quotes each word, so the model's words cannot act as search operators such as `in:trash`."""
    plain = ("".join(c for c in word if c.isprintable() and c != '"') for word in words)
    quoted = [f'"{word}"' for word in plain if any(c.isalnum() for c in word)]
    after = math.ceil(since.timestamp()) - 1  # Gmail may leave out the exact second
    return " ".join([*quoted, f"after:{after}"])
