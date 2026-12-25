"""The gate to the AI of another company (ADR 0021). It is the only code that sends a text there.

It takes nothing but an `Article`, which only the news connector makes from public websites. So there is no way to pass it a
mail, a message or a question of the user by mistake. Keep it that way: never add a parameter for text, or make an `Article` elsewhere.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from pydantic import ValidationError

from harness.agents.news import (
    FENCE,
    MAX_POINTS,
    SUMMARY_INSTRUCTION,
    article_prompt,
)
from harness.connectors.credential_manager import CredentialManagerError
from harness.connectors.outside_ai import (
    Connected,
    KeyStore,
    OutsideAiError,
    Provider,
    ask,
    connect,
    find_provider,
)
from harness.schemas import Article, NewsReport, NewsSummary, OutsideSend, SendStatus
from harness.storage import OutsideRepository

logger = logging.getLogger(__name__)

MAX_ARTICLE_BYTES = 60_000

_INSTRUCTION = f"""{SUMMARY_INSTRUCTION}
Answer with one JSON object and nothing else: {{"summary": "two to four sentences", "points": ["up to five key facts, one short
sentence each"]}}
"""

type Ask = Callable[[Provider, Connected, str, str], str]
type Connect = Callable[[Provider, str], Connected]


class OutsideNews:
    def __init__(
        self,
        keys: KeyStore,
        sends: OutsideRepository,
        ask: Ask = ask,
        connect_to: Connect = connect,
    ) -> None:
        self._keys, self._sends = keys, sends
        self._ask, self._connect_to = ask, connect_to

    def connected(self) -> tuple[Provider, Connected] | None:
        """None is off, and so is everything that is not clear. Read each time, so that "off" counts at once."""
        try:
            connected = self._keys.load()
        except CredentialManagerError:
            return None
        provider = find_provider(connected.provider) if connected else None
        return (provider, connected) if provider and connected else None

    def readable(self) -> bool:
        """If not, nothing is sent, but there may be a key that could not be read."""
        try:
            self._keys.load()
        except CredentialManagerError:
            return False
        return True

    def connect(self, provider: Provider, key: str) -> None:
        connected = self._connect_to(provider, key)
        try:
            self._keys.save(connected)
        except CredentialManagerError as error:
            raise OutsideAiError(str(error)) from None

    def turn_off(self) -> None:
        """Deletes the key. What was sent before cannot be taken back."""
        try:
            self._keys.delete()
        except CredentialManagerError as error:
            raise OutsideAiError(str(error)) from None

    def record(self, limit: int = 20) -> list[OutsideSend]:
        return self._sends.latest(limit)

    def summarize(self, article: Article) -> NewsSummary | None:
        """None if outside AI is off. Raises `OutsideAiError` if there is no usable answer."""
        if (now := self.connected()) is None:
            return None
        provider, connected = now
        prompt, cut = article_prompt(article, MAX_ARTICLE_BYTES)
        # First: if it cannot be recorded, it is not sent.
        send = OutsideSend(
            ai=f"{provider.name} ({connected.model})",
            title=article.headline.title,
            characters=len(prompt),
        )
        try:
            row = self._sends.add(send)
        except Exception as error:
            logger.error("a send could not be recorded: %s", type(error).__name__)
            raise OutsideAiError("nothing was sent, because it could not be recorded") from None
        status = SendStatus.FAILED
        try:
            answer = self._ask(provider, connected, _INSTRUCTION, prompt)
            report = NewsReport.model_validate_json(FENCE.sub("", answer))
            status = SendStatus.ANSWERED
        except ValidationError:
            raise OutsideAiError("it gave no usable summary") from None
        finally:
            self._finish(row, status)
        return NewsSummary(
            headline=article.headline,
            summary=report.summary,
            points=report.points[:MAX_POINTS],
            maybe_partial=article.maybe_partial,
            cut=cut,
            made_by=provider.name,
        )

    def _finish(self, row: int, status: SendStatus) -> None:
        try:
            self._sends.finish(row, status)
        except Exception as error:  # the row still says that the text may be outside
            logger.error("the end of a send was not recorded: %s", type(error).__name__)


def pretend_to_connect(provider: Provider, key: str) -> Connected:
    """For `--fake`: any key works, and none is sent."""
    return Connected(provider=provider.id, model="made-up", key="made-up")


def pretend_to_ask(provider: Provider, connected: Connected, instruction: str, text: str) -> str:
    """For `--fake`: nothing leaves this PC."""
    report = NewsReport(
        summary=f"This is a made-up summary. With a real key, {provider.name} would write it.",
        points=["Nothing was sent, because this is made-up data."],
    )
    return report.model_dump_json()
