"""Sends through the Gmail account of the user."""

from __future__ import annotations

import base64
from email.header import Header
from email.mime.text import MIMEText
from email.policy import compat32

from pydantic import BaseModel, ConfigDict, Field

from harness.connectors.gmail.auth import AccessToken
from harness.connectors.gmail.google import Send
from harness.connectors.outbox.google import OutboxError, outbox_errors, send, send_message
from harness.schemas import NewReply


class _Message(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    raw: str = Field(repr=False)
    threadId: str = Field(min_length=1)  # noqa: N815  (Google's name)


class GmailOutbox:
    def __init__(self, token: AccessToken, send: Send = send) -> None:
        self._token = token
        self._send = send

    def send(self, reply: NewReply) -> None:
        """Gmail fills in who it is from. The conversation exists only in the mailbox that was read."""
        if not reply.thread_id:
            raise OutboxError("Not sent: the conversation of this mail is not known. Press Refresh")
        message = _Message(raw=to_raw(reply), threadId=reply.thread_id).model_dump_json()
        with outbox_errors():
            send_message(self._send, self._token.get(), message)


def to_raw(reply: NewReply) -> str:
    # Not `EmailMessage`: it encodes long IDs of other emails, which breaks them.
    message = MIMEText(reply.text.replace("\n", "\r\n"), "plain", "utf-8")
    message["To"] = reply.to
    charset = "us-ascii" if reply.subject.isascii() else "utf-8"
    message["Subject"] = Header(reply.subject, charset, header_name="Subject").encode()
    if reply.message_ids:
        message["In-Reply-To"] = reply.message_ids[-1]
        message["References"] = " ".join(reply.message_ids)
    raw = message.as_bytes(policy=compat32.clone(linesep="\r\n"))
    return base64.urlsafe_b64encode(raw).decode()
