"""The trace of a run: which step belongs to which, its sums, and that it holds no text and stays on this PC."""

from __future__ import annotations

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from opentelemetry import trace as global_trace
from pydantic import ValidationError

from harness.core import tracing
from harness.core.traces import build_trace, tasks_by_span, to_otlp
from harness.core.tracing import begin, root_id, step, trace_id, turn
from harness.schemas import SpanRecord, StepFacts, StepKind, StepStatus, Task
from harness.storage import AuditRepository, Database, HistoryRepository

RUN = "762cebd1dd94433286856a27d5d5c83d"
START = datetime(2027, 3, 9, 14, 30, tzinfo=UTC)


class ListRecorder:
    def __init__(self) -> None:
        self.spans: list[SpanRecord] = []

    def record_span(self, span: SpanRecord) -> None:
        self.spans.append(span)


@pytest.fixture
def recorder() -> ListRecorder:
    return ListRecorder()


def tree(spans: list[SpanRecord]) -> list[tuple[int, str, str]]:
    trace = build_trace(spans)
    assert trace
    return [(s.depth, s.span.kind.value, s.span.name) for s in trace.steps]


def made(
    kind: StepKind,
    name: str,
    start: float,
    seconds: float,
    number: int,
    parent: int | None = None,
    **facts: object,
) -> SpanRecord:
    begins = START + timedelta(seconds=start)
    return SpanRecord.model_validate(
        {
            "run_id": RUN,
            "span_id": f"{number:016x}",
            "parent_id": f"{parent:016x}" if parent else None,
            "kind": kind,
            "name": name,
            "started_at": begins,
            "ended_at": begins + timedelta(seconds=seconds),
            **facts,
        }
    )


def test_each_step_belongs_to_the_one_it_was_made_for(recorder: ListRecorder) -> None:
    email = begin(recorder, RUN, StepKind.AGENT, "email")
    with turn(recorder, RUN, "email"):
        begin(recorder, RUN, StepKind.MODEL, "fake").end(prompt_tokens=5, output_tokens=2)
    critic = begin(recorder, RUN, StepKind.AGENT, "critic")
    with turn(recorder, RUN, "email"):  # sent back, while the critic is still at work
        begin(recorder, RUN, StepKind.MODEL, "fake").end()
    with turn(recorder, RUN, "critic"):
        begin(recorder, RUN, StepKind.MODEL, "fake").end()
    critic.end()
    email.end(StepStatus.PARTIAL)
    begin(recorder, RUN, StepKind.EMBEDDING, "nomic").end()
    assert tree(recorder.spans) == [
        (0, "agent", "email"),
        (1, "turn", "1"),
        (2, "model", "fake"),
        (1, "agent", "critic"),
        (2, "turn", "1"),
        (3, "model", "fake"),
        (1, "turn", "2"),
        (2, "model", "fake"),
        (0, "embedding", "nomic"),
    ]
    models = [span.agent for span in recorder.spans if span.kind is StepKind.MODEL]
    assert models == ["email", "email", "critic"]
    assert RUN not in tracing._agents, "nothing is left in memory"
    assert recorder not in tracing._processor.recorders.values()


def test_steps_of_one_tick_of_the_clock_keep_their_order(
    recorder: ListRecorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clock of Windows can stand still for some milliseconds."""
    now = time.time_ns()
    for module in ("harness.core.tracing", "opentelemetry.sdk.trace"):
        monkeypatch.setattr(f"{module}.time_ns", lambda: now)
    outer = begin(recorder, RUN, StepKind.AGENT, "email")
    inner = begin(recorder, RUN, StepKind.AGENT, "critic")
    with turn(recorder, RUN, "email"):
        pass
    inner.end()
    outer.end()
    assert tree(recorder.spans) == [(0, "agent", "email"), (1, "agent", "critic"), (1, "turn", "1")]


def test_runs_at_the_same_time_do_not_mix(recorder: ListRecorder) -> None:
    async def work(run_id: str) -> None:
        agent = begin(recorder, run_id, StepKind.AGENT, run_id)
        with turn(recorder, run_id, run_id):
            await asyncio.sleep(0)
            begin(recorder, run_id, StepKind.MODEL, "fake").end()
        agent.end()

    async def both() -> None:
        await asyncio.gather(work("one"), work("two"))

    asyncio.run(both())
    for run_id in ("one", "two"):
        spans = [span for span in recorder.spans if span.run_id == run_id]
        assert [depth for depth, _, _ in tree(spans)] == [0, 1, 2]
        assert {span.agent for span in spans} == {run_id}


def test_other_libraries_cannot_see_or_change_our_steps(recorder: ListRecorder) -> None:
    before = global_trace.get_tracer_provider()
    with step(recorder, RUN, StepKind.TOOL, "search_emails", "email") as ours:
        seen = global_trace.get_current_span()
        assert not seen.get_span_context().is_valid
        with global_trace.get_tracer("library").start_as_current_span("other") as other:
            other.set_attribute("prompt", "secret")
        assert ours.span
        ours.span.set_attribute("prompt", "secret")  # even then it is not kept
    assert global_trace.get_tracer_provider() is before is not tracing._provider
    [span] = recorder.spans
    assert "secret" not in span.model_dump_json() + to_otlp(RUN, recorder.spans)


def test_a_failure_leaves_only_its_class(recorder: ListRecorder) -> None:
    with (
        pytest.raises(ValueError, match="mail text"),
        step(recorder, RUN, StepKind.TOOL, "search_emails", "email"),
    ):
        raise ValueError("mail text")
    begin(recorder, RUN, StepKind.MODEL, "fake").end(StepStatus.ERROR, "mail text")
    assert [(s.status, s.error_type) for s in recorder.spans] == [
        (StepStatus.ERROR, "ValueError"),
        (StepStatus.ERROR, "Error"),
    ]
    with pytest.raises(ValidationError):
        StepFacts(kind=StepKind.TOOL, name="t", error_type="mail text")


def test_a_broken_record_does_not_disturb_the_run(caplog: pytest.LogCaptureFixture) -> None:
    class Broken:
        def record_span(self, span: SpanRecord) -> None:
            raise OSError("disk full")

    with step(Broken(), RUN, StepKind.TOOL, "t", "email"):
        pass
    assert "OSError" in caplog.text and "disk full" not in caplog.text


def test_work_outside_of_a_run_is_not_traced(recorder: ListRecorder) -> None:
    with turn(recorder, None, "email"):
        begin(recorder, None, StepKind.MODEL, "fake").end()
    assert recorder.spans == []


def test_time_and_tokens_are_counted_once() -> None:
    spans = [
        made(StepKind.AGENT, "search", 0, 10, 1, agent="search"),
        made(StepKind.TOOL, "find_passages", 0, 3, 2, 1, agent="search"),
        made(StepKind.EMBEDDING, "n", 1, 1, 3, 2, agent="search", waited_s=0.25, prompt_tokens=10),
        made(
            StepKind.MODEL,
            "m",
            4,
            5,
            4,
            1,
            agent="search",
            waited_s=2,
            prompt_tokens=100,
            output_tokens=20,
        ),
    ]
    trace = build_trace(spans)
    assert trace
    assert (trace.seconds, trace.model_s, trace.waited_s, trace.tool_s) == (10, 3.75, 2.25, 2)
    assert trace.other_s == 2
    [sums] = trace.agents
    assert (sums.model_calls, sums.tool_calls) == (2, 1)
    assert (sums.prompt_tokens, sums.output_tokens) == (110, 20)
    assert build_trace([]) is None


def test_steps_of_an_agent_at_work_or_in_a_circle_are_still_shown_once() -> None:
    spans = [
        made(StepKind.MODEL, "open", 0, 1, 1, 99),
        made(StepKind.TURN, "1", 1, 1, 2, 3),
        made(StepKind.TURN, "2", 1, 1, 3, 2),
    ]
    assert tree(spans) == [(0, "model", "open")]


def test_a_step_finds_the_task_that_started_with_it() -> None:
    tasks = [
        Task(run_id=RUN, agent="news", goal=goal, started_at=START + timedelta(seconds=at))
        for goal, at in (("first", 0), ("second", 5))
    ]
    later = made(StepKind.AGENT, "news", 5.01, 1, 2)
    assert tasks_by_span(tasks, [later])[later.span_id].goal == "second"


def test_the_file_follows_opentelemetry() -> None:
    spans = [
        made(StepKind.AGENT, "email", 0, 2, 1, agent="email"),
        made(StepKind.MODEL, "m", 0, 1, 2, 1, agent="email", prompt_tokens=7, status="error"),
    ]
    [resource] = json.loads(to_otlp(RUN, spans))["resourceSpans"]
    root, agent, model = resource["scopeSpans"][0]["spans"]
    assert {span["traceId"] for span in (root, agent, model)} == {RUN}
    assert "parentSpanId" not in root
    assert agent["parentSpanId"] == root["spanId"] == root_id(RUN)
    assert model["parentSpanId"] == agent["spanId"]
    assert (agent["name"], model["name"]) == ("invoke_agent email", "chat m")
    assert int(model["endTimeUnixNano"]) - int(model["startTimeUnixNano"]) == 10**9
    assert model["status"] == {"code": 2}
    values = {entry["key"]: entry["value"] for entry in model["attributes"]}
    assert values["gen_ai.usage.input_tokens"] == {"intValue": "7"}
    assert values["gen_ai.operation.name"] == {"stringValue": "chat"}
    assert values["gen_ai.request.model"] == {"stringValue": "m"}


def test_any_run_id_gives_a_valid_trace_id() -> None:
    assert trace_id(RUN) == RUN
    for odd in ("run-1", "0" * 32):
        assert len(trace_id(odd)) == 32 and int(trace_id(odd), 16)


def test_steps_read_back_as_written_and_go_when_old(tmp_path: Path) -> None:
    database = Database(tmp_path / "harness.db")
    audit = AuditRepository(database)
    spans = [
        made(StepKind.AGENT, "email", 0, 2, 1, agent="email"),
        made(StepKind.MODEL, "m", 1, 1, 2, 1, waited_s=0.5, status="error", error_type="Timeout"),
    ]
    for span in reversed(spans):
        audit.record_span(span)
    history = HistoryRepository(database)
    assert history.run_spans(RUN) == spans
    assert history.run_spans("other") == []
    assert audit.delete_before(START + timedelta(days=1)) == 2
    assert history.run_spans(RUN) == []


def test_steps_keep_their_order_while_the_clock_stands_still(
    recorder: ListRecorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clock of Windows can give the same time to several steps."""
    now = tracing.time.time_ns()
    monkeypatch.setattr(tracing.time, "time_ns", lambda: now)
    email = begin(recorder, RUN, StepKind.AGENT, "email")
    for seconds in (0, 3):  # the longer one would come first if both had the same start
        with turn(recorder, RUN, "email"):
            now += seconds * 10**9
    email.end()
    assert tree(recorder.spans) == [(0, "agent", "email"), (1, "turn", "1"), (1, "turn", "2")]


def test_a_clock_that_is_set_back_does_not_spoil_later_steps(
    recorder: ListRecorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = tracing.time.time_ns()
    monkeypatch.setattr(tracing.time, "time_ns", lambda: now)
    begin(recorder, RUN, StepKind.MODEL, "fake").end()
    now -= 3600 * 10**9
    later = begin(recorder, RUN, StepKind.MODEL, "fake")
    now += 2 * 10**9
    later.end()
    assert recorder.spans[-1].seconds == 2
