"""The model class every agent uses: local Ollama only, one call at a time, one record per call."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import AsyncGenerator, Iterator
from contextlib import aclosing, contextmanager
from contextvars import ContextVar
from typing import Any, Protocol
from urllib.parse import urlsplit

from google.adk.models.lite_llm import LiteLlm, LiteLLMClient
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from pydantic import PrivateAttr

from harness.core.tracing import SpanRecorder, begin
from harness.llm.gpu_lock import GPU_LOCK
from harness.llm.settings import LlmSettings, require_local_model
from harness.llm.tokenizer import use_bundled_tokenizers
from harness.schemas import ModelCallRecord, ModelCallStatus, StepKind, StepStatus

logger = logging.getLogger(__name__)

# Set before anything imports LiteLLM (ADK does so on first use).
os.environ["LITELLM_MODE"] = "PRODUCTION"  # DEV mode loads .env on import
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"  # else it downloads a price list
os.environ["ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS"] = "false"  # keep prompts out of traces
use_bundled_tokenizers()  # else the first call may download a tokenizer file

# LiteLLM globals that can redirect a call or hand its content to other code.
_FORBIDDEN_LITELLM_GLOBALS = (
    "api_base",
    "model_alias_map",
    "callbacks",
    "input_callback",
    "success_callback",
    "failure_callback",
    "_async_input_callback",
    "_async_success_callback",
    "_async_failure_callback",
)

_run_id: ContextVar[str | None] = ContextVar("harness_run_id", default=None)


@contextmanager
def run_context(run_id: str) -> Iterator[None]:
    """Tag every model and tool call made inside this block with `run_id`."""
    token = _run_id.set(run_id)
    try:
        yield
    finally:
        _run_id.reset(token)


def current_run_id() -> str | None:
    """The run ID set by the innermost `run_context`, if any."""
    return _run_id.get()


class ModelCallError(Exception):
    """A model call failed. Holds no provider text, because ADK logs exceptions with tracebacks."""

    def __init__(self, cause: Exception) -> None:
        self.error_type = type(cause).__name__
        status = getattr(cause, "status_code", None) or getattr(cause, "code", None)
        self.status_code = status if isinstance(status, int) else None
        super().__init__(f"model call failed: {self.error_type} (status {self.status_code})")


class RunLimitError(Exception):
    """One piece of work used more of the model than it may. Reaches the agents as a `ModelCallError`."""


class CallBudget(Protocol):
    """How much one piece of work may use the model. In the harness this is `harness.core.guard.Budget`."""

    def take(self) -> None:
        """Raises `RunLimitError` if nothing is left."""

    def spent(self, seconds: float) -> None: ...


class ModelCallRecorder(SpanRecorder, Protocol):
    """Where call records go. In the harness this is `harness.storage.AuditRepository`."""

    def record(self, call: ModelCallRecord) -> None: ...


def record_call(recorder: ModelCallRecorder, call: ModelCallRecord) -> None:
    """A broken recorder must not lose a good answer or hide the real error."""
    try:
        recorder.record(call)
    except Exception as error:
        logger.error("model_call record failed: %s", type(error).__name__)


class _NoRedirectClient(LiteLLMClient):
    """Sends each call through its own HTTP client that refuses redirects."""

    async def acompletion(self, model: Any, messages: Any, tools: Any, **kwargs: Any) -> Any:
        from litellm.llms.custom_httpx.http_handler import AsyncHTTPHandler

        http: Any = AsyncHTTPHandler(timeout=kwargs.get("timeout"), follow_redirects=False)
        streaming = False
        try:
            reply = await super().acompletion(model, messages, tools, client=http, **kwargs)
            streaming = bool(kwargs.get("stream"))
        finally:
            if not streaming:
                await http.close()
        return self._read_then_close(reply, http) if streaming else reply

    @staticmethod
    async def _read_then_close(chunks: Any, http: Any) -> AsyncGenerator[Any, None]:
        try:
            async for chunk in chunks:
                yield chunk
        finally:
            await http.close()


def _prepare_litellm(api_base: str) -> None:
    """Check and set the LiteLLM state that decides where prompts can go. Runs before each call."""
    import litellm

    for name in _FORBIDDEN_LITELLM_GLOBALS:
        if getattr(litellm, name):
            raise RuntimeError(f"litellm.{name} must stay unset: it could expose prompts")

    # A proxy would see the prompts, so never use one for this machine.
    litellm.disable_aiohttp_trust_env = True
    hosts = ["localhost", "127.0.0.1", "::1", urlsplit(api_base).hostname or ""]
    for variable in ("NO_PROXY", "no_proxy"):
        current = [host for host in os.environ.get(variable, "").split(",") if host]
        os.environ[variable] = ",".join(dict.fromkeys([*current, *filter(None, hosts)]))

    # Both libraries log whole prompts at DEBUG. Set per call, since either may reset its level.
    _raise_level("google_adk", logging.INFO)
    # Their warnings quote tool names, which the model writes and can copy from an email.
    _raise_level("google_adk.google.adk.models.lite_llm", logging.ERROR)
    _raise_level("google_adk.google.adk.flows.llm_flows.tools._caller", logging.ERROR)
    _raise_level("LiteLLM", logging.WARNING)


def _raise_level(name: str, minimum: int) -> None:
    target = logging.getLogger(name)
    if target.level < minimum:
        target.setLevel(minimum)


def _check_request(llm_request: LlmRequest, model: str) -> None:
    require_local_model(model)
    options = llm_request.config.http_options
    if options and (options.extra_body or options.headers):
        # LiteLLM merges extra_body over the final request, so it could replace the checked model.
        raise ValueError("http_options.extra_body and headers are not allowed")


def _inline_tool_refs(llm_request: LlmRequest) -> None:
    """Write nested types out in full. Ollama drops `$ref` from tool parameters, so the model would
    never learn which values such a parameter takes."""
    for tool in llm_request.config.tools or []:
        for declaration in getattr(tool, "function_declarations", None) or []:
            schema = declaration.parameters_json_schema
            if isinstance(schema, dict) and "$defs" in schema:
                rest = {key: value for key, value in schema.items() if key != "$defs"}
                declaration.parameters_json_schema = _inline(rest, schema["$defs"], ())


def _inline(node: Any, defs: dict[str, Any], parents: tuple[str, ...]) -> Any:
    if isinstance(node, list):
        return [_inline(item, defs, parents) for item in node]
    if not isinstance(node, dict):
        return node
    plain = {key: _inline(value, defs, parents) for key, value in node.items() if key != "$ref"}
    if not isinstance(ref := node.get("$ref"), str):
        return plain
    name = ref.removeprefix("#/$defs/")
    if name in parents:
        raise ValueError(f"tool parameter type {name} contains itself")
    return {**_inline(defs[name], defs, (*parents, name)), **plain}


class LocalLlm(LiteLlm):
    """`LiteLlm` limited to Ollama on this machine and serialized through the GPU lock.

    Partial chunks are yielded while the lock is held, so do not start another model call while
    reading them, and wrap a stream in `contextlib.aclosing` if you may stop early. Complete
    responses are yielded after the lock is released, because ADK runs tools (which may call a model
    themselves) before it asks this generator for the next item.
    """

    _api_base: str = PrivateAttr()
    _recorder: ModelCallRecorder = PrivateAttr()
    _budget: CallBudget | None = PrivateAttr()

    def __init__(
        self,
        settings: LlmSettings,
        recorder: ModelCallRecorder,
        *,
        llm_client: LiteLLMClient | None = None,
        budget: CallBudget | None = None,
    ) -> None:
        super().__init__(
            model=settings.model,
            api_base=settings.api_base,
            timeout=settings.timeout_s,
            num_ctx=settings.num_ctx,
            think=settings.think,  # always sent: Ollama thinks by default if it is missing
            llm_client=llm_client or _NoRedirectClient(),
        )
        self._api_base = settings.api_base
        self._recorder = recorder
        self._budget = budget

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        model = llm_request.model or self.model  # same precedence as LiteLlm
        complete: list[LlmResponse] = []
        prompt_tokens: int | None = None
        output_tokens: int | None = None
        status = ModelCallStatus.ERROR
        error_type: str | None = None
        name = model.removeprefix("ollama_chat/")
        step = begin(self._recorder, current_run_id(), StepKind.MODEL, name)
        begun_at = queued_at = time.perf_counter()
        started_at: float | None = None
        try:
            if self._budget:
                try:
                    self._budget.take()
                except RunLimitError as error:
                    raise ModelCallError(error) from None
            _check_request(llm_request, model)
            _inline_tool_refs(llm_request)
            _prepare_litellm(self._api_base)
            queued_at = time.perf_counter()  # the first import takes seconds; it is not queueing
            failure: ModelCallError | None = None
            async with GPU_LOCK:
                started_at = time.perf_counter()
                try:
                    async with aclosing(
                        super().generate_content_async(llm_request, stream)
                    ) as replies:
                        async for reply in replies:
                            if usage := reply.usage_metadata:
                                prompt_tokens = usage.prompt_token_count
                                output_tokens = usage.candidates_token_count
                            if reply.error_code:
                                code = reply.error_code
                                error_type = str(getattr(code, "value", code))
                            if reply.partial:
                                yield reply
                            else:
                                complete.append(reply)
                except Exception as error:
                    failure = ModelCallError(error)
            if failure:  # raised out here so the original is not attached as its context
                raise failure
            status = ModelCallStatus.ERROR if error_type else ModelCallStatus.OK
        except GeneratorExit:
            status = ModelCallStatus.ABANDONED
            raise
        except asyncio.CancelledError:
            status = ModelCallStatus.CANCELLED
            raise
        except ModelCallError as error:
            error_type = error.error_type
            raise
        except BaseException as error:
            error_type = type(error).__name__
            raise
        finally:
            ended_at = time.perf_counter()
            step.end(
                StepStatus(status),
                error_type,
                waited_s=(started_at or ended_at) - begun_at,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
            )
            if self._budget and started_at:
                self._budget.spent(ended_at - started_at)
            record_call(
                self._recorder,
                ModelCallRecord(
                    run_id=current_run_id(),
                    model=model,
                    status=status,
                    queue_wait_s=(started_at or ended_at) - queued_at,
                    duration_s=ended_at - (started_at or ended_at),
                    prompt_tokens=prompt_tokens,
                    output_tokens=output_tokens,
                    error_type=error_type,
                ),
            )
        for reply in complete:
            yield reply
