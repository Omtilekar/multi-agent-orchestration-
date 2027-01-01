"""Records the steps of a run as OpenTelemetry spans, on this PC only.

The harness has a tracer provider of its own and never makes it the global one, and it keeps the current step in a
variable of its own. So ADK, LiteLLM and MCP, which also know OpenTelemetry, can neither add their spans, some of which hold
prompts and answers, nor write into ours. No exporter that uses the network is set up (ADR 0026).

A run is one trace. It has no span of its own, because a run can go on after a wait for the user:
`harness.core.traces` adds one around the others.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Any, Protocol

from opentelemetry.context import Context
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.sampling import ALWAYS_ON
from opentelemetry.trace import (
    NonRecordingSpan,
    Span,
    SpanContext,
    SpanKind,
    Status,
    StatusCode,
    TraceFlags,
    format_span_id,
    set_span_in_context,
)

from harness.schemas import SpanRecord, StepFacts, StepKind, StepStatus

logger = logging.getLogger(__name__)

SERVICE = "local-harness"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

# The names that OpenTelemetry has agreed on for generative AI, and our own ones with `harness.` in front.
_OPERATIONS = {
    StepKind.AGENT: "invoke_agent",
    StepKind.MODEL: "chat",
    StepKind.EMBEDDING: "embeddings",
    StepKind.TOOL: "execute_tool",
}
_NAMES = {
    StepKind.AGENT: "gen_ai.agent.name",
    StepKind.TURN: "harness.turn",
    StepKind.MODEL: "gen_ai.request.model",
    StepKind.EMBEDDING: "gen_ai.request.model",
    StepKind.TOOL: "gen_ai.tool.name",
}
_FACTS = {
    "agent": "gen_ai.agent.name",
    "kind": "harness.step",
    "status": "harness.status",
    "error_type": "error.type",
    "waited_s": "harness.model.waited_s",
    "prompt_tokens": "gen_ai.usage.input_tokens",
    "output_tokens": "gen_ai.usage.output_tokens",
}
_RUN = "harness.run_id"


class SpanRecorder(Protocol):
    """Where the steps go. In the harness this is `harness.storage.AuditRepository`."""

    def record_span(self, span: SpanRecord) -> None: ...


def trace_id(run_id: str) -> str:
    """The run ID itself, which is made like a trace ID."""
    if re.fullmatch(r"[0-9a-f]{32}", run_id) and int(run_id, 16):
        return run_id
    return hashlib.sha256(run_id.encode()).hexdigest()[:32]


def root_id(run_id: str) -> str:
    """The ID of the span around the whole run."""
    return hashlib.sha256(f"run {run_id}".encode()).hexdigest()[:16]


def span_name(facts: StepFacts) -> str:
    return f"{_OPERATIONS.get(facts.kind, facts.kind)} {facts.name}"


def to_attributes(facts: StepFacts) -> dict[str, str | int | float]:
    values = facts.model_dump(mode="json", include=set(_FACTS))
    found = {_FACTS[name]: value for name, value in values.items() if value is not None}
    found[_NAMES[facts.kind]] = facts.name
    if facts.kind in _OPERATIONS:
        found["gen_ai.operation.name"] = _OPERATIONS[facts.kind]
    if facts.kind in (StepKind.MODEL, StepKind.EMBEDDING):
        found["gen_ai.provider.name"] = "ollama"
    return found


def _from_attributes(attributes: Mapping[str, Any]) -> dict[str, Any]:
    """Only what we know by name, so nothing else can get into the database."""
    values = {name: attributes.get(key) for name, key in _FACTS.items()}
    return {**values, "name": attributes[_NAMES[StepKind(attributes["harness.step"])]]}


class _ToRecorder(SpanProcessor):
    """Hands each finished span to the recorder that its step was started with."""

    def __init__(self) -> None:
        self.recorders: dict[int, SpanRecorder] = {}

    def on_end(self, span: ReadableSpan) -> None:
        context, attributes = span.get_span_context(), span.attributes or {}
        recorder = self.recorders.pop(context.span_id, None) if context else None
        if context is None or recorder is None:
            return
        run_id = str(attributes[_RUN])
        parent = format_span_id(span.parent.span_id) if span.parent else None
        start, end = span.start_time or 0, span.end_time or 0
        recorder.record_span(
            SpanRecord(
                **_from_attributes(attributes),
                run_id=run_id,
                span_id=format_span_id(context.span_id),
                parent_id=None if parent == root_id(run_id) else parent,
                started_at=_EPOCH + timedelta(microseconds=start // 1000),
                ended_at=_EPOCH + timedelta(microseconds=max(start, end) // 1000),
            )
        )


_processor = _ToRecorder()
# Everything is given here, so that no environment variable can change it.
_provider = TracerProvider(
    sampler=ALWAYS_ON, resource=Resource({"service.name": SERVICE}), shutdown_on_exit=False
)
_provider.add_span_processor(_processor)
_tracer = _provider.get_tracer("harness")


class Step:
    """A step that goes on until `end`. A trace that cannot be recorded never disturbs the run."""

    def __init__(self, run_id: str, kind: StepKind, name: str, agent: str | None) -> None:
        self.run_id, self.kind, self.name, self.agent = run_id, kind, name, agent
        self.span: Span | None = None
        self.turns = 0

    def end(
        self,
        status: StepStatus = StepStatus.OK,
        error_type: str | None = None,
        *,
        waited_s: float | None = None,
        prompt_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        _forget(self)
        if (span := self.span) is None:
            return
        self.span = None
        try:
            # An error code of a model server could be any text.
            known = error_type is None or re.fullmatch(r"\w{1,100}", error_type)
            facts = StepFacts(
                kind=self.kind,
                name=self.name,
                agent=self.agent,
                status=status,
                error_type=error_type if known else "Error",
                waited_s=waited_s,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
            )
            span.set_attributes({**to_attributes(facts), _RUN: self.run_id})
            if status is StepStatus.ERROR:
                span.set_status(Status(StatusCode.ERROR))
            span.end(time.time_ns())
        except Exception as failure:
            _processor.recorders.pop(span.get_span_context().span_id, None)
            logger.error("span record failed: %s (run %s)", type(failure).__name__, self.run_id)


_current: ContextVar[Step | None] = ContextVar("harness_step", default=None)
"""The turn or tool that the code is in."""
_agents: dict[str, list[Step]] = {}
"""The agents at work, by run. Not in a `ContextVar`, because an agent starts and ends in different steps of a graph."""
_lock = Lock()
_last_start = 0


def _start_time() -> int:
    """Now, but never the same for two steps, because their order comes from it. The clock of Windows can stand still for
    some milliseconds. The smallest difference that is kept is a microsecond."""
    global _last_start
    with _lock:
        now = time.time_ns()
        # Much earlier than the last one: the clock was set back, so start again from there.
        if 0 <= _last_start + 1000 - now < 10**9:
            now = _last_start + 1000
        _last_start = now
        return now


def _forget(step: Step) -> None:
    if step.kind is not StepKind.AGENT:
        return
    with _lock:
        steps = _agents.get(step.run_id, [])
        if step in steps:
            steps.remove(step)
        if not steps:
            _agents.pop(step.run_id, None)


def _parent(run_id: str, kind: StepKind, agent: str | None) -> Step | None:
    current = _current.get()
    if current and current.run_id == run_id and kind is not StepKind.AGENT:
        return current
    with _lock:
        steps = _agents.get(run_id, [])
        own = [step for step in steps if step.agent == agent]
        # An agent that starts while others are at work belongs to the one that started last.
        found = own if own and kind is not StepKind.AGENT else steps
        return found[-1] if found else None


def begin(
    recorder: SpanRecorder, run_id: str | None, kind: StepKind, name: str, agent: str | None = None
) -> Step:
    """`name` and `agent` must be our own names. Work outside of any run is not traced. The caller must end the step."""
    if run_id is None:
        return Step("", kind, name, agent)
    parent = _parent(run_id, kind, agent)
    if kind is StepKind.AGENT:
        agent = name
    step = Step(run_id, kind, name, agent or (parent.agent if parent else None))
    if kind is StepKind.AGENT:
        with _lock:
            _agents.setdefault(run_id, []).append(step)
    try:
        otel_kind = (
            SpanKind.CLIENT if kind in (StepKind.MODEL, StepKind.EMBEDDING) else SpanKind.INTERNAL
        )
        step.span = _tracer.start_span(
            span_name(StepFacts(kind=kind, name=name)),
            _context(run_id, parent),
            otel_kind,
            start_time=_start_time(),
        )
        _processor.recorders[step.span.get_span_context().span_id] = recorder
    except Exception as failure:
        logger.error("span start failed: %s (run %s)", type(failure).__name__, run_id)
    return step


def _context(run_id: str, parent: Step | None) -> Context:
    if parent and parent.span:
        return set_span_in_context(parent.span, Context())
    root = SpanContext(
        int(trace_id(run_id), 16), int(root_id(run_id), 16), True, TraceFlags(TraceFlags.SAMPLED)
    )
    return set_span_in_context(NonRecordingSpan(root), Context())


@contextmanager
def step(
    recorder: SpanRecorder, run_id: str | None, kind: StepKind, name: str, agent: str | None = None
) -> Iterator[Step]:
    """A step around the block. What starts in the block belongs to it."""
    started = begin(recorder, run_id, kind, name, agent)
    token = _current.set(started)
    try:
        yield started
    except asyncio.CancelledError:
        started.end(StepStatus.CANCELLED)
        raise
    except BaseException as error:
        # Our own errors carry the class of what went wrong.
        started.end(StepStatus.ERROR, getattr(error, "error_type", None) or type(error).__name__)
        raise
    else:
        started.end()
    finally:
        _current.reset(token)


@contextmanager
def turn(recorder: SpanRecorder, run_id: str | None, agent: str) -> Iterator[Step]:
    """An agent is asked once."""
    owner = _parent(run_id, StepKind.TURN, agent) if run_id else None
    number = 1
    if owner:
        owner.turns += 1
        number = owner.turns
    with step(recorder, run_id, StepKind.TURN, str(number), agent) as started:
        yield started
