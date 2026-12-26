"""Puts the recorded steps of one run together: as a tree with its sums, and as a file in the format of OpenTelemetry."""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from harness.core.tracing import SERVICE, root_id, span_name, to_attributes, trace_id
from harness.schemas import SpanRecord, StepKind, StepStatus, Task

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_MODELS = (StepKind.MODEL, StepKind.EMBEDDING)


@dataclass(frozen=True)
class Shown:
    span: SpanRecord
    depth: int
    """0 for what belongs to the run itself."""


@dataclass
class AgentSums:
    """What one agent did itself, without the agents that it started."""

    agent: str | None
    model_calls: int = 0
    tool_calls: int = 0
    prompt_tokens: int = 0
    output_tokens: int = 0
    model_s: float = 0
    tool_s: float = 0


@dataclass(frozen=True)
class Trace:
    steps: list[Shown] = field(repr=False)
    agents: list[AgentSums]
    started_at: datetime
    seconds: float
    model_s: float
    """Of the model at work."""
    waited_s: float
    """Until a model began."""
    tool_s: float
    """Of the tools, without the models that they used."""

    @property
    def other_s(self) -> float:
        """Our own code, and the time in which nothing was recorded, such as a wait for the user."""
        return max(self.seconds - self.model_s - self.waited_s - self.tool_s, 0)


def build_trace(spans: Sequence[SpanRecord]) -> Trace | None:
    """None if nothing was recorded, as for runs from before there were traces."""
    if not spans:
        return None
    known = {span.span_id for span in spans}
    children: defaultdict[str | None, list[SpanRecord]] = defaultdict(list)
    for span in sorted(spans, key=lambda span: (span.started_at, -span.seconds)):
        # The step above it is missing while it is still going on, or if the harness crashed in it.
        children[span.parent_id if span.parent_id in known else None].append(span)

    steps: list[Shown] = []
    waiting = [Shown(span, 0) for span in reversed(children[None])]
    while waiting:  # no recursion, and each step only once, whatever is in the database
        step = waiting.pop()
        steps.append(step)
        below = children.pop(step.span.span_id, [])
        waiting += [Shown(span, step.depth + 1) for span in reversed(below)]

    inside: defaultdict[str | None, float] = defaultdict(float)
    for span in spans:
        if span.kind in _MODELS:
            inside[span.parent_id] += span.seconds
    agents: dict[str | None, AgentSums] = {}
    waited_s = 0.0
    for shown in steps:
        span = shown.span
        sums = agents.setdefault(span.agent, AgentSums(span.agent))
        if span.kind in _MODELS:
            sums.model_calls += 1
            sums.prompt_tokens += span.prompt_tokens or 0
            sums.output_tokens += span.output_tokens or 0
            sums.model_s += model_seconds(span)
            waited_s += span.seconds - model_seconds(span)
        elif span.kind is StepKind.TOOL:
            sums.tool_calls += 1
            sums.tool_s += max(span.seconds - inside[span.span_id], 0)
    started_at = min(span.started_at for span in spans)
    return Trace(
        steps=steps,
        agents=list(agents.values()),
        started_at=started_at,
        seconds=(max(span.ended_at for span in spans) - started_at).total_seconds(),
        model_s=sum(sums.model_s for sums in agents.values()),
        waited_s=waited_s,
        tool_s=sum(sums.tool_s for sums in agents.values()),
    )


def model_seconds(span: SpanRecord) -> float:
    """How long the model itself worked."""
    return max(span.seconds - (span.waited_s or 0), 0)


def tasks_by_span(tasks: Iterable[Task], spans: Iterable[SpanRecord]) -> dict[str, Task]:
    """The task of each agent step: the one that this agent started at the same time."""
    found = {}
    own = defaultdict(list)
    for task in tasks:
        own[task.agent].append(task)
    for span in spans:
        if span.kind is StepKind.AGENT and own[span.name]:
            found[span.span_id] = min(
                own[span.name],
                key=lambda task: abs((task.started_at or task.created_at) - span.started_at),
            )
    return found


def to_otlp(run_id: str, spans: Sequence[SpanRecord]) -> str:
    """The trace as OTLP JSON, which tools such as Jaeger can open. `spans` must not be empty."""
    trace, root = trace_id(run_id), root_id(run_id)
    first, last = min(span.started_at for span in spans), max(span.ended_at for span in spans)
    whole = {
        "traceId": trace,
        "spanId": root,
        "name": f"invoke_workflow {SERVICE}",
        "kind": 1,
        **_times(first, last),
        "attributes": _attributes({"gen_ai.operation.name": "invoke_workflow"}),
        "status": {},
    }
    shown = [
        {
            "traceId": trace,
            "spanId": span.span_id,
            "parentSpanId": span.parent_id or root,
            "name": span_name(span),
            "kind": 3 if span.kind in _MODELS else 1,  # CLIENT and INTERNAL
            **_times(span.started_at, span.ended_at),
            "attributes": _attributes(to_attributes(span)),
            "status": {"code": 2} if span.status is StepStatus.ERROR else {},
        }
        for span in spans
    ]
    scope = {"scope": {"name": "harness"}, "spans": [whole, *shown]}
    resource = {"attributes": _attributes({"service.name": SERVICE})}
    return json.dumps({"resourceSpans": [{"resource": resource, "scopeSpans": [scope]}]}, indent=1)


def _times(start: datetime, end: datetime) -> dict[str, str]:
    """As text, because the numbers are too large for some JSON readers."""
    return {"startTimeUnixNano": _nanoseconds(start), "endTimeUnixNano": _nanoseconds(end)}


def _nanoseconds(moment: datetime) -> str:
    return str((moment - _EPOCH) // timedelta(microseconds=1) * 1000)


def _attributes(values: dict[str, str | int | float] | dict[str, str]) -> list[dict[str, Any]]:
    def typed(value: str | int | float) -> dict[str, Any]:
        if isinstance(value, str):
            return {"stringValue": value}
        return {"intValue": str(value)} if isinstance(value, int) else {"doubleValue": value}

    return [{"key": key, "value": typed(value)} for key, value in values.items()]
