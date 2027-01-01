"""The drawings of the Project tab, as SVG made on the server."""

from __future__ import annotations

from collections.abc import Sequence

from harness.api.dashboard.html import Markup, element
from harness.api.home.project.facts import BOXES, QUESTIONS, Engine, Model

_PLACES = {  # x, y, width, height
    "gmail": (20, 160, 170, 54),
    "slack-app": (20, 226, 170, 54),
    "sites": (20, 292, 170, 54),
    "github": (20, 446, 170, 54),
    "calendar": (20, 512, 170, 54),
    "you": (260, 50, 170, 54),
    "planner": (490, 50, 190, 54),
    "filter": (260, 160, 130, 186),
    "mail-agents": (490, 160, 190, 54),
    "slack-agent": (490, 226, 190, 54),
    "news-agent": (490, 292, 190, 54),
    "chat-agent": (490, 358, 190, 54),
    "critic": (760, 160, 170, 120),
    "code": (490, 446, 190, 120),
    "page": (1010, 160, 150, 406),
    "model": (260, 604, 440, 54),
    "database": (720, 604, 440, 54),
}
_WIRES = (
    "M190 187 H260",
    "M190 253 H260",
    "M190 319 H260",
    "M190 473 H490",
    "M190 539 H490",
    "M430 77 H490",
    "M585 104 V136",
    "M390 187 H490",
    "M390 253 H490",
    "M390 319 H490",
    "M680 187 H760",
    "M680 253 H760",
    "M930 220 H1010",
    "M680 319 H1010",
    "M680 385 H1010",
    "M680 506 H1010",
)


def architecture() -> Markup:
    boxes = []
    for box in BOXES:
        x, y, width, height = _PLACES[box.key]
        middle = y + height / 2
        boxes.append(
            element(
                "a",
                element("rect", x=x, y=y, width=width, height=height, rx=10),
                element("text", box.name, x=x + width / 2, y=middle - 3, class_="name"),
                element("text", box.hint, x=x + width / 2, y=middle + 16, class_="hint"),
                href=f"#{box.key}",
                class_=f"box {box.key}",
            )
        )
    return element(
        "svg",
        element("rect", x=226, y=10, width=964, height=670, rx=20, class_="pc"),
        element("text", "Internet", x=20, y=38, class_="place"),
        element("text", "This PC", x=1172, y=38, class_="place end"),
        element("rect", x=474, y=136, width=222, height=292, rx=14, class_="team"),
        element("text", "Kept apart from each other", x=710, y=420, class_="note"),
        element(
            "marker",
            element("path", d="M0 0 L8 4 L0 8 z", class_="arrow"),
            id="arrow",
            viewBox="0 0 8 8",
            refX=8,
            refY=4,
            markerWidth=5,
            markerHeight=5,
            orient="auto",
        ),
        *(element("path", d=path, class_="wire", marker_end="url(#arrow)") for path in _WIRES),
        element("path", d="M790 160 C770 124 660 124 640 160", class_="wire back"),
        element("text", "sends back, at most twice", x=716, y=126, class_="note"),
        *boxes,
        viewBox="0 0 1200 690",
        class_="architecture",
        role="group",
        aria_label="How data and questions travel through the agents",
    )


# ------------------------------------------------------------------------------ speed and quality

_W, _H, _LEFT, _RIGHT, _TOP, _BOTTOM = 860, 430, 56, 40, 16, 52
_MOST, _LOW = 300, 55
_LABELS = {  # where the name goes: dx, dy, anchor
    "bonsai-2:9b": (10, -10, "start"),
    "bonsai-2:4b": (11, 5, "start"),
    "bonsai-2:2b": (0, -13, "middle"),
    "bonsai-2:27b": (11, 5, "start"),
    "qwen3.5:9b-q4_K_M": (0, 24, "middle"),
    "qwen3.5:4b-q4_K_M": (9, 21, "start"),
    "qwen3.5:4b-q8_0": (0, -13, "middle"),
    "qwen3.5:2b-q4_K_M": (11, 5, "start"),
    "qwen3.5:2b-q8_0": (0, -13, "middle"),
    "qwen3.5:2b-bf16": (0, 24, "middle"),
}


def speed_and_quality(models: Sequence[Model]) -> Markup:
    def across(speed: float) -> float:
        return round(_LEFT + speed / _MOST * (_W - _LEFT - _RIGHT), 1)

    def up(percent: float) -> float:
        return round(_TOP + (100 - percent) / (100 - _LOW) * (_H - _TOP - _BOTTOM), 1)

    grid = []
    for percent in range(60, 101, 10):
        y = up(percent)
        grid.append(element("line", x1=_LEFT, x2=_W - _RIGHT, y1=y, y2=y))
        grid.append(element("text", f"{percent}%", x=_LEFT - 8, y=y + 4, class_="tick end"))
    for speed in range(0, _MOST + 1, 50):
        grid.append(element("text", str(speed), x=across(speed), y=_H - 30, class_="tick middle"))
    points = []
    for number, model in enumerate(models):
        x, y = across(model.speed), up(100 * model.right / QUESTIONS)
        dx, dy, anchor = _LABELS[model.key]
        size = model.name.rpartition(" ")[2]
        points.append(
            element(
                "g",
                element(
                    "title",
                    f"{model.name}, {model.weights}: {model.speed:.0f} tokens per second,"
                    f" {model.right} of {QUESTIONS} right, {model.memory_gb} GB",
                ),
                element("circle", cx=x, cy=y, r=18, class_="touch"),
                element("circle", cx=x, cy=y, r=6, class_="point"),
                element(
                    "text",
                    f"{size}, {model.weights}" + ("" if number else " (ours)"),
                    x=x + dx,
                    y=y + dy,
                    text_anchor=anchor,
                    class_=None if number else "ours",
                ),
                class_="first" if model.name.startswith("Bonsai") else "second",
            )
        )
    return element(
        "svg",
        *grid,
        element(
            "text",
            "Tokens written per second",
            x=(_LEFT + _W - _RIGHT) / 2,
            y=_H - 6,
            class_="tick",
        ),
        *points,
        viewBox=f"0 0 {_W} {_H}",
        class_="plot",
        role="img",
        aria_label="Speed and right answers of ten models. The table below has the numbers.",
    )


# ------------------------------------------------------------------------------ engines


def engine_speeds(engines: Sequence[Engine]) -> Markup:
    left, width, row = 210, 560, 62
    most = max(max(engine.one, engine.four) for engine in engines)
    rows = []
    for number, engine in enumerate(engines):
        y = number * row + 8
        bars = []
        for place, (value, kind) in enumerate(((engine.one, "first"), (engine.four, "second"))):
            length = round(width * value / most, 1)
            top = y + place * 22
            bars.append(
                element(
                    "g",
                    element("path", d=_bar(left, top, length, 20)),
                    element("text", f"{value:.0f}", x=left + length + 8, y=top + 15),
                    class_=kind,
                )
            )
        rows.append(
            element(
                "g",
                element(
                    "title",
                    f"{engine.name}: {engine.one:.0f} tokens per second for one user,"
                    f" {engine.four:.0f} for four at once",
                ),
                element("text", engine.name, x=left - 14, y=y + 26, class_="end"),
                *bars,
            )
        )
    height = len(engines) * row
    return element(
        "svg",
        *rows,
        element("line", x1=left, x2=left, y1=0, y2=height - 4, class_="base"),
        viewBox=f"0 0 860 {height}",
        class_="plot",
        role="img",
        aria_label="Tokens per second of each engine. The table below has the numbers.",
    )


def _bar(x: float, y: float, width: float, height: float) -> str:
    """Round only where it ends."""
    return f"M{x} {y} h{width - 4:.1f} q4 0 4 4 v{height - 8} q0 4 -4 4 h-{width - 4:.1f} z"
