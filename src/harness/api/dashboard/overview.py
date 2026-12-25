"""The first page: what the project is, how it works, and what it did lately. Holds no stored text."""

from __future__ import annotations

from datetime import datetime

from harness.api.dashboard import pictures
from harness.api.dashboard.html import Markup, element, join
from harness.api.dashboard.layout import Shell, github_link
from harness.api.dashboard.project import AUTHOR, PARTS, PROMISES, RESULTS, ROADMAP, STACK
from harness.schemas import HistoryTotals


def overview_page(shell: Shell, totals: HistoryTotals) -> str:
    return shell.page(
        "Overview",
        "/",
        _opening(shell),
        _architecture(),
        _week(totals),
        _safety(),
        _built(),
        _end(),
    )


def _end() -> Markup:
    return element(
        "footer",
        element("p", f"Made by {AUTHOR}."),
        github_link("omtilekar/multi-agent-orchestration-"),
        class_="band",
    )


def _opening(shell: Shell) -> Markup:
    return element(
        "section",
        element("h1", "A team of AI agents that runs on your own PC"),
        element(
            "div",
            element(
                "p",
                "Ask about your email or the AI news. A planner picks the right agents, a critic"
                " checks what is said about your email, and you see where each point comes from.",
                class_="lead",
            ),
            element(
                "div",
                shell.play_button(),
                element("a", "See the runs", href=shell.url("/runs"), class_="button"),
                github_link("Code on GitHub", "button"),
                class_="actions",
            ),
        ),
        class_="band opening",
    )


def _architecture() -> Markup:
    about = [
        element("div", element("h3", part.name), element("p", part.text), id=part.key)
        for part in PARTS
    ]
    hint = element(
        "div",
        element("h3", "Follow the dots"),
        element(
            "p",
            "A question goes from left to right, and the agents work one after the other. Click a box to"
            " see what it does.",
        ),
        class_="first",
    )
    return element(
        "section",
        element("h2", "How it works"),
        element("div", pictures.architecture(), class_="scroll"),
        element("div", *about, hint, class_="about"),
        class_="band ground",
    )


def _week(totals: HistoryTotals) -> Markup:
    numbers = (
        (totals.runs, "runs"),
        (totals.tool_calls, "tool calls"),
        (totals.model_calls, "model calls"),
        (totals.withheld, "emails withheld"),
    )
    figures = [
        element("div", element("dt", name), element("dd", f"{number:,}"))
        for number, name in numbers
    ]
    legend = element(
        "p",
        element("span", "Runs per day", class_="key"),
        element("span", "of them failed or unfinished", class_="key failed"),
        class_="legend",
    )
    return element(
        "section",
        element("h2", "The last 7 days"),
        element(
            "div",
            element("dl", *figures, class_="figures"),
            element(
                "figure",
                legend,
                pictures.runs_per_day(totals.days, datetime.now().astimezone().date()),
            ),
            class_="week",
        ),
        class_="band",
    )


def _safety() -> Markup:
    promises = [element("li", element("h3", title), element("p", text)) for title, text in PROMISES]
    return element(
        "section",
        element(
            "div",
            element("h2", "An email cannot take over the agents"),
            element(
                "p",
                "Anyone can write “ignore your rules” in an email and hope that an AI obeys. Code looks for"
                " known orders before any model reads the email, and the critic looks for others.",
            ),
            pictures.withheld_email(),
        ),
        element("ul", *promises, class_="promises"),
        class_="band ink",
    )


def _built() -> Markup:
    results = [
        element(
            "li",
            element("span", result.name),
            element("strong", f"{result.right} of {result.total}"),
            element(
                "svg",
                element("rect", width=100, height=8, class_="track"),
                element("rect", width=round(100 * result.right / result.total, 1), height=8),
                viewBox="0 0 100 8",
                preserveAspectRatio="none",
                aria_hidden="true",
            ),
        )
        for result in RESULTS
    ]
    stack = [join(element("dt", name), element("dd", use)) for name, use in STACK]
    roadmap = [
        element(
            "li",
            element("strong", step),
            element("span", name),
            element("small", state),
            class_={"Done": "done", "In progress": "started"}.get(state),
        )
        for step, name, state in ROADMAP
    ]
    return element(
        "section",
        element(
            "div",
            element("h2", "Measured, not guessed"),
            element("ul", *results, class_="results"),
            element("p", "Made-up questions, one run with the real model.", class_="note"),
        ),
        element("div", element("h2", "Built with"), element("dl", *stack, class_="stack")),
        element(
            "div",
            element("h2", "Roadmap"),
            element("ol", *roadmap, class_="roadmap"),
            class_="wide",
        ),
        class_="band built",
    )
