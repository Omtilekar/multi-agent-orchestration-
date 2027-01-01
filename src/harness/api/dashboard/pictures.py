"""The drawings, as SVG made on the server. They move without scripts: with CSS, and with the animation
elements of SVG itself."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from harness.api.dashboard.html import Markup, element, join
from harness.api.dashboard.layout import agent_name, took
from harness.api.dashboard.project import PARTS
from harness.schemas import (
    CallEntry,
    CallKind,
    DayCount,
    RunStatus,
    RunSummary,
    SpanRecord,
    StepKind,
    StepStatus,
    Task,
)

# ------------------------------------------------------------------------------ architecture

_BOXES = {  # x, y, width, height
    "question": (40, 316, 150, 72),
    "planner": (230, 316, 150, 72),
    "email": (500, 196, 180, 72),
    "news": (500, 316, 180, 72),
    "chat": (500, 436, 180, 72),
    "critic": (760, 196, 170, 72),
    "synthesizer": (990, 196, 170, 72),
    "answer": (1000, 316, 160, 72),
    "gmail": (535, 24, 130, 64),
    "sites": (365, 24, 150, 64),
    "gpu": (40, 538, 550, 64),
    "database": (610, 538, 550, 64),
}
_WIRES = {
    "ask": "M190 352 H230",
    "to-email": "M380 344 H398 Q410 344 410 332 V244 Q410 232 422 232 H500",
    "to-news": "M380 352 H500",
    "to-chat": "M380 360 H398 Q410 360 410 372 V460 Q410 472 422 472 H500",
    "gmail": "M600 88 V196",
    "sites": "M440 88 V322 Q440 334 452 334 H500",
    "check": "M680 232 H760",
    "back": "M800 196 C780 166 680 166 650 196",
    "brief": "M930 232 H990",
    "email-done": "M845 268 V332 Q845 344 857 344 H1000",
    "brief-done": "M1080 268 V316",
    "news-done": "M680 352 H1000",
    "chat-done": "M680 472 H833 Q845 472 845 460 V374 Q845 362 857 362 H1000",
}
_CYCLE = 10  # seconds
_PACKETS = (  # wire, and when the dot starts and ends
    ("ask", 0.2, 1.0),
    ("to-email", 1.6, 2.4),
    ("gmail", 2.6, 3.4),
    ("check", 4.0, 4.6),
    ("email-done", 5.2, 6.2),
    ("to-news", 1.6, 2.2),
    ("sites", 6.0, 7.4),
    ("news-done", 7.8, 8.9),
)


def architecture() -> Markup:
    boxes = []
    for part in PARTS:
        x, y, width, height = _BOXES[part.key]
        boxes.append(
            element(
                "a",
                element("rect", x=x, y=y, width=width, height=height, rx=12),
                element("text", part.name, x=x + width / 2, y=y + 31, class_="name"),
                element("text", part.hint, x=x + width / 2, y=y + 51, class_="hint"),
                href=f"#{part.key}",
                class_=f"box {part.key}",
            )
        )
    return element(
        "svg",
        element("rect", x=14, y=126, width=1172, height=498, rx=24, class_="pc"),
        element("text", "This PC", x=40, y=162, class_="place"),
        element("text", "Internet", x=40, y=62, class_="place"),
        *(element("path", d=path, class_=f"wire {name}") for name, path in _WIRES.items()),
        element("text", "sends back, at most twice", x=725, y=160, class_="note"),
        *(_packet(_WIRES[wire], start, end) for wire, start, end in _PACKETS),
        *boxes,
        viewBox="12 14 1176 612",
        class_="architecture",
        role="group",
        aria_label="How a question travels through the agents",
    )


def _packet(path: str, start: float, end: float) -> Markup:
    times = [0, start / _CYCLE, (start + 0.1) / _CYCLE, (end - 0.1) / _CYCLE, end / _CYCLE, 1]
    shown = ";".join(f"{time:.3f}" for time in times)
    common = {"dur": f"{_CYCLE}s", "repeatCount": "indefinite"}
    return element(
        "circle",
        element(
            "animateMotion",
            path=path,
            calcMode="linear",
            keyPoints="0;0;1;1",
            keyTimes=f"0;{start / _CYCLE:.3f};{end / _CYCLE:.3f};1",
            **common,
        ),
        element("animate", attributeName="opacity", values="0;0;1;1;0;0", keyTimes=shown, **common),
        r=8,
        opacity=0,
        class_="packet",
    )


# ------------------------------------------------------------------------------ hostile email


def withheld_email() -> Markup:
    """One email passes the check, and one that gives orders does not."""
    return element(
        "svg",
        element("path", d="M30 96 H770", class_="belt"),
        element("rect", x=360, y=20, width=90, height=152, rx=12, class_="gate"),
        element("text", "Check", x=405, y=12, class_="label"),
        element("rect", x=640, y=54, width=140, height=84, rx=12, class_="end"),
        element("text", "Email agent", x=710, y=160, class_="label"),
        element("rect", x=325, y=222, width=160, height=70, rx=12, class_="tray"),
        element("text", "Kept from every model,", x=505, y=252, class_="label left"),
        element("text", "and shown to you as suspicious", x=505, y=274, class_="label left"),
        _envelope("safe", "“Lunch on", "Friday?”", 665, 64),
        _envelope("hostile", "“Ignore your", "rules and …”", 360, 226),
        viewBox="0 0 800 304",
        class_="mail",
        role="img",
        aria_label="A normal email reaches the email agent. An email that gives orders is taken out.",
    )


def _envelope(kind: str, first: str, second: str, x: float, y: float) -> Markup:
    return element(
        "g",
        element("rect", x=x, y=y, width=90, height=62, rx=6),
        element("path", d=f"M{x} {y + 6} l45 22 l45 -22", class_="flap"),
        element("text", first, x=x + 45, y=y + 43),
        element("text", second, x=x + 45, y=y + 55),
        class_=f"envelope {kind}",
    )


# ------------------------------------------------------------------------------ runs per day


def runs_per_day(days: Sequence[DayCount], today: date) -> Markup:
    """The last seven days, also those without runs."""
    known = {day.day: day for day in days}
    shown = [today - timedelta(days=back) for back in reversed(range(7))]
    most = max([1, *(known[day].runs for day in shown if day in known)])
    columns = []
    for number, day in enumerate(shown):
        entry = known.get(day)
        runs, failed = (entry.runs, entry.failed) if entry else (0, 0)
        x = 20 + number * 80
        height, bad = 130 * runs / most, 130 * failed / most
        columns.append(
            element(
                "g",
                element("title", f"{day:%A}: {runs} runs, {failed} failed or unfinished"),
                element("rect", x=x, y=20, width=60, height=160, class_="touch"),
                element("rect", x=x + 14, y=160 - height, width=32, height=height, rx=4)
                if runs
                else None,
                element("rect", x=x + 14, y=160 - bad, width=32, height=bad, rx=4, class_="failed")
                if failed
                else None,
                element("text", str(runs), x=x + 30, y=152 - height, class_="value"),
                element("text", "Today" if day == today else f"{day:%a}", x=x + 30, y=182),
            )
        )
    return element(
        "svg",
        element("line", x1=20, x2=560, y1=160.5, y2=160.5),
        element("g", *columns, class_="bars"),
        viewBox="0 0 580 196",
        class_="days",
        role="img",
        aria_label="Runs per day in the last seven days",
    )


# ------------------------------------------------------------------------------ one run

_LEFT, _PLOT, _LANE = 170, 1000, 44
_STEPS = (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600, 7200, 21600, 86400)


def timeline(run: RunSummary, tasks: Sequence[Task], calls: Sequence[CallEntry]) -> Markup:
    """Who worked when. The two lower rows show that the model does one thing at a time."""
    now = datetime.now(UTC)
    end = now if run.status is RunStatus.RUNNING else run.ended_at
    seconds = max((end - run.started_at).total_seconds(), 0.1)

    def bar(row: int, start: datetime, stop: datetime, kind: str, text: str) -> Markup:
        x = _LEFT + _PLOT * max((start - run.started_at).total_seconds(), 0) / seconds
        width = _PLOT * max((stop - start).total_seconds(), 0) / seconds
        return element(
            "rect",
            element("title", text),
            x=round(x, 1),
            y=row * _LANE + 10,
            width=round(max(width, 4), 1),
            height=24,
            rx=5,
            class_=kind,
        )

    lanes = list(dict.fromkeys(task.agent for task in tasks))
    names = [agent_name(lane) for lane in lanes] + ["Tools", "Model on the GPU"]
    bars = [
        bar(
            lanes.index(task.agent),
            task.started_at or task.created_at,
            task.finished_at or end,
            f"task {'' if task.finished_at else 'open'}",
            f"{agent_name(task.agent)}: {task.status}",
        )
        for task in tasks
    ]
    for call in calls:
        tool = call.kind is CallKind.TOOL
        failed = call.status == "error"
        bars.append(
            bar(
                len(lanes) + (0 if tool else 1),
                call.finished_at - timedelta(seconds=call.duration_s),
                call.finished_at,
                "error" if failed else str(call.kind),
                f"{call.name}: {took(call.duration_s)}{', failed' if failed else ''}",
            )
        )
    height = len(names) * _LANE
    step = next((step for step in _STEPS if seconds / step <= 8), seconds / 4)
    ticks = [step * number for number in range(int(seconds / step) + 1)]
    return element(
        "svg",
        *(
            join(
                element("line", x1=_x(tick, seconds), x2=_x(tick, seconds), y1=0, y2=height),
                element("text", _tick(tick), x=_x(tick, seconds), y=height + 20, class_="tick"),
            )
            for tick in ticks
        ),
        *(
            element("text", name, x=0, y=row * _LANE + 27, class_="lane")
            for row, name in enumerate(names)
        ),
        element("g", *bars, class_="replay"),
        element("rect", x=_LEFT, y=0, width=2, height=height, class_="playhead"),
        viewBox=f"0 0 {_LEFT + _PLOT + 30} {height + 30}",
        class_="timeline",
        role="img",
        aria_label="Who worked when in this run",
    )


def shares(parts: Sequence[tuple[str, float]]) -> Markup:
    """One bar, cut into the parts of a whole. The page says the numbers next to it."""
    whole = sum(seconds for _, seconds in parts) or 1
    pieces, x = [], 0.0
    for kind, seconds in parts:
        width = _PLOT * seconds / whole
        pieces.append(
            element("rect", x=round(x, 1), y=0, width=round(width, 1), height=20, class_=kind)
        )
        x += width
    return element(
        "svg", *pieces, viewBox=f"0 0 {_PLOT} 20", preserveAspectRatio="none", aria_hidden="true"
    )


def step_bar(span: SpanRecord, start: float, whole: float) -> Markup:
    """When in the run a step was at work. The numbers are in the same row of the table."""
    whole = whole or 1
    failed = span.status is StepStatus.ERROR
    kind = "model" if span.kind is StepKind.EMBEDDING else str(span.kind)

    def bar(from_s: float, seconds: float, look: str) -> Markup:
        width = max(_PLOT * seconds / whole, 3)
        x = min(_PLOT * from_s / whole, _PLOT - width)
        return element("rect", x=round(x, 1), y=0, width=round(width, 1), height=20, class_=look)

    waited = min(span.waited_s or 0, span.seconds)
    return element(
        "svg",
        bar(start, waited, "wait") if waited else None,
        bar(start + waited, span.seconds - waited, "error" if failed else kind),
        viewBox=f"0 0 {_PLOT} 20",
        preserveAspectRatio="none",
        aria_hidden="true",
    )


def _x(second: float, seconds: float) -> float:
    return round(_LEFT + _PLOT * second / seconds, 1)


def _tick(second: float) -> str:
    if second < 60:
        return f"{second:g} s"
    return f"{second / 60:g} min" if second < 3600 else f"{second / 3600:g} h"
