"""Turns text into vectors with a local Ollama model, under the same rules as every other model call."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Sequence
from http.client import HTTPException
from typing import Any
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from pydantic import BaseModel, FiniteFloat

from harness.core.tracing import begin
from harness.llm.client import ModelCallError, ModelCallRecorder, current_run_id, record_call
from harness.llm.gpu_lock import GPU_LOCK
from harness.llm.settings import LlmSettings
from harness.schemas import ModelCallRecord, ModelCallStatus, StepKind, StepStatus

TIMEOUT_S = 30


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


# Without a proxy: it would see the text.
_opener = build_opener(ProxyHandler({}), _NoRedirects)


class _Reply(BaseModel):
    embeddings: list[list[FiniteFloat]]
    prompt_eval_count: int | None = None


class LocalEmbedder:
    def __init__(self, settings: LlmSettings, recorder: ModelCallRecorder) -> None:
        self.model = settings.embed_model
        self._url = f"{settings.api_base.rstrip('/')}/api/embed"
        self._recorder = recorder

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One vector per text. Raises only `ModelCallError`, which holds none of the text."""
        body = {
            "model": self.model,
            "input": list(texts),
            # On the processor. On the graphics card it could push out the big model, and loading that
            # again takes far longer than this.
            "options": {"num_gpu": 0},
        }
        # The address was checked by LlmSettings: this machine only.
        request = Request(  # noqa: S310
            self._url, json.dumps(body).encode(), {"Content-Type": "application/json"}
        )
        step = begin(self._recorder, current_run_id(), StepKind.EMBEDDING, self.model)
        queued_at = time.perf_counter()
        started_at: float | None = None
        status, reply = ModelCallStatus.CANCELLED, None
        failure: ModelCallError | None = None
        try:
            async with GPU_LOCK:
                started_at = time.perf_counter()
                try:
                    reply = _Reply.model_validate_json(await asyncio.to_thread(_send, request))
                    if len(reply.embeddings) != len(texts):
                        raise ValueError("wrong number of vectors")
                    status = ModelCallStatus.OK
                except (OSError, HTTPException, ValueError) as error:
                    status, failure = ModelCallStatus.ERROR, ModelCallError(error)
        finally:
            ended_at = time.perf_counter()
            step.end(
                StepStatus(status),
                failure.error_type if failure else None,
                waited_s=(started_at or ended_at) - queued_at,
                prompt_tokens=reply.prompt_eval_count if reply else None,
            )
            record_call(
                self._recorder,
                ModelCallRecord(
                    run_id=current_run_id(),
                    model=self.model,
                    status=status,
                    queue_wait_s=(started_at or ended_at) - queued_at,
                    duration_s=ended_at - (started_at or ended_at),
                    prompt_tokens=reply.prompt_eval_count if reply else None,
                    error_type=failure.error_type if failure else None,
                ),
            )
        if failure or reply is None:  # out here, so the original is not attached as its context
            raise failure or ModelCallError(ValueError())
        return reply.embeddings


def _send(request: Request) -> bytes:
    with _opener.open(request, timeout=TIMEOUT_S) as response:
        body: bytes = response.read()
        return body
