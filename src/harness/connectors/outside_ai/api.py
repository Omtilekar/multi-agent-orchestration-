"""The only place that talks to the AI of another company. It reaches only the addresses in `providers.py`."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from http.client import HTTPException
from typing import Any
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from pydantic import BaseModel, ConfigDict, ValidationError

from harness.connectors.outside_ai.key import Connected
from harness.connectors.outside_ai.providers import PROVIDERS, Provider

_TIMEOUT_S = 120
_CHECK_TIMEOUT_S = 20
_MAX_ANSWER_BYTES = 4_000_000


class OutsideAiError(Exception):
    """In our own words. Never holds the key, the text or what the company answered."""


class _NoRedirects(HTTPRedirectHandler):
    """urllib would send the key along to the new address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_opener = build_opener(_NoRedirects)

Send = Callable[[Request, float], bytes]


def send(request: Request, timeout: float) -> bytes:
    """Once: a second try could cost the user twice."""
    if not any(request.full_url.startswith(provider.base) for provider in PROVIDERS):
        raise ValueError("not an address of a known provider")
    try:
        with _opener.open(request, timeout=timeout) as response:
            body: bytes = response.read(_MAX_ANSWER_BYTES)
            return body
    except HTTPError as error:
        failure = OutsideAiError(_explain(error.code))
    except (OSError, HTTPException):  # URLError and timeouts are OSErrors
        failure = OutsideAiError("it could not be reached")
    raise failure  # out here, so that the answer of the company is not attached


class _Answer(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore", hide_input_in_errors=True)


class _Model(_Answer):
    id: str


class _Models(_Answer):
    data: list[_Model]


class _Message(_Answer):
    content: str | None = None


class _Choice(_Answer):
    message: _Message
    finish_reason: str | None = None


class _Chat(_Answer):
    choices: list[_Choice]


class _Block(_Answer):
    type: str
    text: str = ""


class _ClaudeMessage(_Answer):
    content: list[_Block]
    stop_reason: str | None = None


def connect(provider: Provider, key: str, send: Send = send) -> Connected:
    """Tries the key and picks the model. Sends nothing but the key."""
    key = key.strip()
    if not re.fullmatch(r"[A-Za-z0-9._~+/=-]{8,1000}", key):
        raise OutsideAiError("This is not an API key. Copy it again")
    for other in PROVIDERS:
        if other is not provider and key.startswith(other.key_starts):
            raise OutsideAiError(
                f"This looks like a key for {other.name}, so it was not sent to {provider.name}"
            )
    if (
        provider.key_starts
        and not provider.other_starts
        and not key.startswith(provider.key_starts)
    ):
        raise OutsideAiError(
            f"This does not look like a key for {provider.name}, so it was not sent"
        )
    try:
        answer = _get(provider, provider.key_check, key, send)
        if provider.key_check == "key":
            answer = _get(provider, "models", key, send)
        offered = {model.id.removeprefix("models/") for model in _read(_Models, answer).data}
    except OutsideAiError as error:
        raise OutsideAiError(f"{provider.name} was not connected: {error}") from None
    for model in provider.models:
        if model in offered:
            return Connected(provider=provider.id, model=model, key=key)
    raise OutsideAiError(
        f"The key works, but {provider.name} no longer offers the model that this app knows"
    )


def ask(
    provider: Provider, connected: Connected, instruction: str, text: str, send: Send = send
) -> str:
    """One question, one answer. No tools, and nothing from before."""
    question = {"role": "user", "content": text}
    if provider.speaks_claude:
        body = {
            "model": connected.model,
            "system": instruction,
            "messages": [question],
            **provider.options,
        }
        request = _request(provider, "messages", connected.key, body)
        message = _read(_ClaudeMessage, send(request, _TIMEOUT_S))
        answer = "".join(block.text for block in message.content if block.type == "text")
        complete = message.stop_reason == "end_turn"
    else:
        messages = [{"role": "system", "content": instruction}, question]
        body = {"model": connected.model, "messages": messages, **provider.options}
        request = _request(provider, "chat/completions", connected.key, body)
        chat = _read(_Chat, send(request, _TIMEOUT_S))
        answer = (chat.choices[0].message.content or "") if chat.choices else ""
        complete = bool(chat.choices) and chat.choices[0].finish_reason == "stop"
    if not complete or not answer.strip():
        raise OutsideAiError("it gave no complete answer")
    return answer


def _get(provider: Provider, path: str, key: str, send: Send) -> bytes:
    return send(_request(provider, path, key, None), _CHECK_TIMEOUT_S)


def _request(provider: Provider, path: str, key: str, body: dict[str, Any] | None) -> Request:
    headers = {"Accept": "application/json", "User-Agent": "local-harness"}
    if provider.speaks_claude:
        headers |= {"x-api-key": key, "anthropic-version": "2026-10-21"}
    else:
        headers["Authorization"] = f"Bearer {key}"
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    method = "GET" if data is None else "POST"
    return Request(provider.base + path, data, headers, method=method)  # noqa: S310


def _read[T: BaseModel](kind: type[T], answer: bytes) -> T:
    try:
        return kind.model_validate_json(answer)
    except ValidationError:
        raise OutsideAiError("it sent an answer that this app does not understand") from None


def _explain(status: int) -> str:
    if status in (401, 403):
        return "it refused the key"
    if status == 402:
        return "the account has no credit"
    if status == 429:
        return "the limit or the credit of the account is used up"
    if status >= 500:
        return "it has a problem at the moment"
    return f"it refused the request (HTTP {status})"
