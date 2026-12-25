"""The page that installs the AI: Ollama and the model. And the line on the other pages that leads to it."""

from __future__ import annotations

from harness.api.dashboard.html import Child, Markup, element
from harness.api.home.pages import RELOAD_WHILE_BUSY_S, Frame
from harness.llm.setup import OLLAMA_PAGE, Stage, State

PATH = "/ai"

_MISSING = {
    Stage.NO_OLLAMA: "The AI is not installed yet.",
    Stage.NOT_RUNNING: "The AI is installed, but not running.",
    Stage.NO_MODEL: "The AI still needs its model.",
}
_BUTTON = {
    Stage.NO_OLLAMA: "Install the AI",
    Stage.NOT_RUNNING: "Start the AI",
    Stage.NO_MODEL: "Download the model",
}


def engine_note(state: State) -> Markup | None:
    """None if all is well, or not known yet."""
    if state.doing:
        text, link = "The AI is being installed.", "Show progress"
    elif state.stage in _MISSING:
        text = f"{_MISSING[state.stage]} Until then there are no summaries and replies."
        link = "Set it up"
    else:
        return None
    return element("p", f"{text} ", element("a", link, href=PATH), class_="notice", role="status")


def engine_page(frame: Frame, state: State, model: str) -> str:
    content: list[Child] = []
    if state.doing:
        content.append(element("p", f"{state.doing}...", class_="working", role="status"))
        if state.percent is not None:
            content.append(
                element("progress", max=100, value=state.percent, aria_label="Download so far")
            )
        content.append(
            element("p", "You can use the other pages meanwhile. Keep the PC on.", class_="quiet")
        )
    elif state.stage is Stage.READY:
        content.append(element("p", "The AI is ready. It runs on this PC only."))
        content.append(element("a", "Go to my day", href="/", class_="button primary"))
    elif state.stage is Stage.CHECKING:
        content.append(element("p", "Looking what is installed...", class_="working"))
    else:
        content += [element("p", _MISSING[state.stage]), *_about(state.stage, model)]
        if state.problem:
            content.append(element("p", state.problem, class_="problem", role="alert"))
        button = element("button", _BUTTON[state.stage], type="submit", class_="primary")
        content.append(element("form", button, method="post", action=PATH))
    waits = state.doing or state.stage is Stage.CHECKING
    return frame.page(
        "AI on this PC",
        element("div", element("h1", "AI on this PC"), class_="title"),
        element("section", *content, class_="card engine"),
        reload_after=RELOAD_WHILE_BUSY_S if waits else None,
    )


def closed_page() -> str:
    """Stands alone: the app answers nothing after it, not even the style sheet."""
    head = element("head", element("meta", charset="utf-8"), element("title", "Closed · My day"))
    text = "My day is closed. You can close this tab. The icon on the desktop opens it again."
    body = element("body", element("h1", "Closed"), element("p", text))
    return "<!doctype html>\n" + element("html", head, body, lang="en")


def _about(stage: Stage, model: str) -> list[Child]:
    if stage is Stage.NOT_RUNNING:
        return []
    what = (
        "Ollama, a free program that runs AI on your own PC, and "
        if stage is Stage.NO_OLLAMA
        else ""
    )
    texts: list[Child] = [
        element(
            "p",
            f"One click gets {what}the model {model}. That is a download of several GB, once."
            " Your mail and messages never leave this PC for it.",
        )
    ]
    if stage is Stage.NO_OLLAMA:
        link = element(
            "a", "Ollama's page", href=OLLAMA_PAGE, target="_blank", rel="noopener noreferrer"
        )
        text = "With the click you accept Ollama's license. You can also get it yourself from "
        texts.append(element("p", text, link, ".", class_="quiet"))
    return texts
