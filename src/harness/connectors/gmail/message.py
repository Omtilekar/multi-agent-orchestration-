"""Turns a message from the Gmail API into an `Email` with plain, readable text."""

from __future__ import annotations

import base64
import re
from datetime import UTC, datetime
from email.errors import MessageError
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses, parseaddr
from html import unescape
from html.parser import HTMLParser

from pydantic import BaseModel, ConfigDict, Field

from harness.core.injection import gives_orders_to_an_ai
from harness.schemas import Email, SenderKind
from harness.schemas.outbox import ADDRESS

ADVERTS_LABEL = "CATEGORY_PROMOTIONS"
_NO_REPLY = re.compile(r"[^@]*(?:no|do-?not|dont)[-_.]?reply", re.IGNORECASE)
_MESSAGE_ID = re.compile(r"<[!-;=?-~]{1,250}>")
MAX_REFERENCES = 20


def only_address(header: str) -> str:
    """Empty if the header names nobody or several, or an address that takes no mail."""
    found = getaddresses([header])
    if len(found) != 1 or not re.fullmatch(ADDRESS, found[0][1]) or _NO_REPLY.match(found[0][1]):
        return ""
    return found[0][1]


class _GmailModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)


class _Header(_GmailModel):
    name: str
    value: str = Field(repr=False)


class _Body(_GmailModel):
    data: str = Field(default="", repr=False)


class _Part(_GmailModel):
    mimeType: str = ""  # noqa: N815  (Google's names)
    filename: str = ""
    headers: list[_Header] = []
    body: _Body = _Body()
    parts: list[_Part] = []

    def header(self, name: str) -> str:
        return next((h.value for h in self.headers if h.name.lower() == name), "")


class GmailMessage(_GmailModel):
    id: str
    threadId: str = ""  # noqa: N815
    internalDate: int  # noqa: N815  (milliseconds since 1970)
    labelIds: list[str] = []  # noqa: N815
    snippet: str = Field(default="", repr=False)
    payload: _Part = _Part()

    def to_email(self) -> Email:
        return Email(
            id=self.id,
            sender=_storable(_decoded(self.payload.header("from"))),
            subject=_storable(_decoded(self.payload.header("subject"))),
            received_at=datetime.fromtimestamp(self.internalDate / 1000, UTC),
            unread="UNREAD" in self.labelIds,
            kind=self._kind(),
            body=_storable(self._body()),
            hidden_orders=self._hides_orders(),
            # Not decoded first: a name could then pass as another address.
            answer_to=only_address(self.payload.header("reply-to") or self.payload.header("from")),
            thread_id=self.threadId,
            message_ids=self._message_ids(),
        )

    def _message_ids(self) -> tuple[str, ...]:
        """Without its own ID, the others would not say which email is answered."""
        own = _MESSAGE_ID.findall(self.payload.header("message-id"))
        if len(own) != 1:
            return ()
        earlier = _MESSAGE_ID.findall(self.payload.header("references"))
        return (*earlier[-MAX_REFERENCES:], *own)

    def _kind(self) -> SenderKind:
        if ADVERTS_LABEL in self.labelIds:
            return SenderKind.ADVERTISING
        no_reply = bool(_NO_REPLY.match(parseaddr(self.payload.header("from"))[1]))
        # People do write through discussion lists, which have an address to post to.
        discussion = bool(self.payload.header("list-post")) and not no_reply
        if "CATEGORY_SOCIAL" in self.labelIds or (
            self.payload.header("list-unsubscribe") and not discussion
        ):
            return SenderKind.BULK
        return SenderKind.AUTOMATED if no_reply else SenderKind.PERSON

    def _body(self) -> str:
        texts = [_text(self.payload, kind) for kind in ("text/plain", "text/html")]
        if texts == [None, None]:
            return unescape(self.snippet)
        # Not the snippet if the HTML shows nothing: it can quote what the sender hid.
        return texts[0] or texts[1] or ""

    def _hides_orders(self) -> bool:
        """In what the user does not see. The body that a model gets is checked later, with sender and subject."""
        pages = _raw_html(self.payload)
        texts = [hidden_text(page) for page in pages]
        if _text(
            self.payload, "text/plain"
        ):  # then the HTML, which most programs show, is not the body
            texts += [html_to_text(page) for page in pages]
        return any(map(gives_orders_to_an_ai, texts))


def _raw_html(part: _Part) -> list[str]:
    if part.filename:
        return []
    if part.mimeType.lower() == "text/html":
        return [_decode_body(part)]
    return [page for child in part.parts for page in _raw_html(child)]


def _storable(text: str) -> str:
    """Some character sets can produce half characters, which cannot be written as JSON."""
    return text.encode("utf-8", errors="replace").decode()


def _text(part: _Part, mime_type: str) -> str | None:
    """The text of every part of this type, without attachments. None if there is no such part."""
    if part.filename:
        return None
    if part.mimeType.lower() == mime_type:
        text = _decode_body(part)
        return tidy(html_to_text(text) if mime_type == "text/html" else text)
    found = [_text(child, mime_type) for child in part.parts]
    texts = [text for text in found if text is not None]
    return "\n\n".join(text for text in texts if text) if texts else None


def _decode_body(part: _Part) -> str:
    raw = base64.urlsafe_b64decode(part.body.data + "=" * (-len(part.body.data) % 4))
    message = Message()
    message["Content-Type"] = part.header("content-type").replace("\n", " ").replace("\r", " ")
    named = str(message.get_content_charset("utf-8"))
    # Google usually sends UTF-8, whatever character set the email names. ISO-2022 text would pass as
    # UTF-8 but be unreadable.
    for charset in (named, "utf-8") if named.startswith("iso-2022") else ("utf-8", named):
        try:
            return raw.decode(charset)
        except (LookupError, ValueError):
            continue
    return raw.decode("cp1252", errors="replace")


def _decoded(header: str) -> str:
    if "=?" not in header:
        return header
    try:
        return str(make_header(decode_header(header)))
    except (MessageError, LookupError, ValueError):
        return header


_LONG_LINK = re.compile(r"(https?://[^\s/?#<>\"]{1,100})[^\s<>\"]{40,}")


def tidy(text: str) -> str:
    """Shorten what would waste the model's context: tracking links, blank lines and padding."""
    text = _LONG_LINK.sub(r"\1/...", text)
    lines = (" ".join(line.split()) for line in text.splitlines())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


_BREAKS = frozenset(
    [
        "address",
        "article",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "footer",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    ]
)
_NEVER_SHOWN = frozenset({"script", "style", "title"})
# Only tags that must be closed: a <p> or <td> often is not, and would hide the rest of the email.
_CAN_BE_HIDDEN = frozenset(
    {"a", "b", "center", "div", "em", "font", "i", "span", "strong", "table"}
)
_HIDDEN = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0?\.?0+\s*(?:;|!|$)"
    r"|max-height\s*:\s*0(?:\.0+)?(?:px|em|pt|%)?\s*(?:;|!|$))",
    re.IGNORECASE,
)
_NO_SIZE = re.compile(
    r"(?:^|;)\s*font-size\s*:\s*(?:0(?:\.0+)?(?:px|pt|em|rem|%)?|1(?:px|pt))\s*(?:;|!|$)",
    re.IGNORECASE,
)
_HOLDS_ONLY_TEXT = frozenset({"a", "b", "em", "font", "i", "span", "strong"})
"""Newsletters set the size of a <div> or <td> to 0 to close gaps, and set it again for the text inside."""


class _TextOnly(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.pieces: list[str] = []
        self.hidden: list[str] = []
        """What the sender hid from the reader."""
        self._hidden_by = ""
        self._depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden_by:
            self._depth += tag == self._hidden_by
            self._break_hidden(tag)
            return
        style = dict(attrs).get("style") or ""
        if tag in _NEVER_SHOWN or (tag in _CAN_BE_HIDDEN and _is_hidden(tag, style)):
            self._hidden_by, self._depth = tag, 1
            self._break_hidden(tag)
        elif tag in _BREAKS:
            self.pieces.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._hidden_by:
            self._break_hidden(tag)
        elif tag in _BREAKS:
            self.pieces.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if self._hidden_by:
            self._break_hidden(tag)
        if tag == self._hidden_by:
            self._depth -= 1
            if not self._depth:
                self._hidden_by = ""
        elif tag in _BREAKS and not self._hidden_by:
            self.pieces.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._hidden_by:
            self.pieces.append(data)
        elif self._hidden_by not in _NEVER_SHOWN:
            self.hidden.append(data)

    def _break_hidden(self, tag: str) -> None:
        if tag in _BREAKS:
            self.hidden.append("\n")

    def handle_comment(self, data: str) -> None:
        self.hidden.append(f"\n{data}\n")


def _is_hidden(tag: str, style: str) -> bool:
    return bool(_HIDDEN.search(style) or (tag in _HOLDS_ONLY_TEXT and _NO_SIZE.search(style)))


def html_to_text(html: str) -> str:
    """The visible text. Text that the sender hid from the reader is left out where that is easy."""
    parser = _TextOnly()
    parser.feed(html)
    parser.close()
    return "".join(parser.pieces)


def hidden_text(html: str) -> str:
    parser = _TextOnly()
    parser.feed(html)
    parser.close()
    return "".join(parser.hidden)
