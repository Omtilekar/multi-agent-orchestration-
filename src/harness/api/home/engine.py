"""The page that installs the AI: Ollama and the model. And the line on the other pages that leads to it."""

from __future__ import annotations

from harness.api.dashboard.html import Child, Markup, element
from harness.api.home.pages import RELOAD_WHILE_BUSY_S, Frame
from harness.core.hardware import Pc
from harness.llm.choices import CHOICES, ModelChoice, suggest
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


def engine_page(frame: Frame, state: State, model: str, pc: Pc) -> str:
    """`model` is the one in use, or the one that would be."""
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
        content.append(element("p", f"It uses {_title(model)}.", class_="quiet"))
        content.append(element("a", "Go to my day", href="/", class_="button primary"))
        content.append(
            element(
                "details",
                element("summary", "Use another model"),
                _choose(model, pc, chosen=model, button="Use this model"),
            )
        )
    elif state.stage is Stage.CHECKING:
        content.append(element("p", "Looking what is installed...", class_="working"))
    else:
        content.append(element("p", _MISSING[state.stage]))
        if state.problem:
            content.append(element("p", state.problem, class_="problem", role="alert"))
        if state.stage is Stage.NOT_RUNNING:
            button = element("button", _BUTTON[state.stage], type="submit", class_="primary")
            content.append(element("form", button, method="post", action=PATH))
        else:
            content += _about(state.stage)
            content.append(_choose(model, pc, chosen=suggest(pc).name, button=_BUTTON[state.stage]))
        if state.stage is Stage.NO_OLLAMA:
            content.append(_by_hand())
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
    text = "My day is closed. You can close this tab. To open it again, click its icon."
    body = element("body", element("h1", "Closed"), element("p", text))
    return "<!doctype html>\n" + element("html", head, body, lang="en")


def _about(stage: Stage) -> list[Child]:
    ollama = "Ollama, a free program that runs AI on your own PC, and "
    what = ollama if stage is Stage.NO_OLLAMA else ""
    texts: list[Child] = [
        element(
            "p",
            f"One click gets {what}the model that you choose. Your mail and messages never leave this PC for it.",
        )
    ]
    if stage is Stage.NO_OLLAMA:
        texts.append(element("p", "With the click you accept Ollama's license.", class_="quiet"))
    return texts


def _choose(model: str, pc: Pc, *, chosen: str, button: str) -> Markup:
    suggested = suggest(pc)
    choices = list(CHOICES)
    if model not in {choice.name for choice in choices}:  # from the settings file
        choices.append(ModelChoice(model, "Your own", 0, "From the settings file."))
    rows = []
    for choice in choices:
        size = f", {choice.download_gb} GB to download" if choice.download_gb else ""
        rows.append(
            element(
                "label",
                element(
                    "input",
                    type="radio",
                    name="model",
                    value=choice.name,
                    checked="" if choice.name == chosen else None,
                ),
                element(
                    "span",
                    element(
                        "b",
                        choice.title,
                        element("span", "Fits this PC", class_="fits")
                        if choice is suggested and _known(pc)
                        else None,
                    ),
                    element("small", f"{choice.name}{size}"),
                    element("small", choice.about),
                ),
                class_="choice",
            )
        )
    return element(
        "form",
        element("p", _describe(pc), class_="quiet"),
        element("fieldset", element("legend", "Which model?"), *rows),
        element("button", button, type="submit", class_="primary"),
        method="post",
        action=PATH,
        class_="settings",
    )


def _known(pc: Pc) -> bool:
    return pc.ram_gb is not None or pc.graphics_gb is not None


def _describe(pc: Pc) -> str:
    if not _known(pc):
        return "What this PC has could not be read. If in doubt, take Standard."
    if pc.graphics_gb is None:
        card = "Its graphics card could not be read."
    elif pc.graphics_gb == 0:
        card = "It has no graphics card with memory of its own, so answers take longer."
    else:
        card = f"Its graphics card, {pc.graphics_name}, has {pc.graphics_gb} GB of its own."
    return f"This PC has {pc.ram_gb} GB of memory. {card}" if pc.ram_gb else card


def _title(model: str) -> str:
    title = next((choice.title for choice in CHOICES if choice.name == model), None)
    return f"the {title} model, {model}" if title else model


def _by_hand() -> Markup:
    page = element(
        "a", "Ollama's page", href=OLLAMA_PAGE, target="_blank", rel="noopener noreferrer"
    )
    return element(
        "details",
        element("summary", "Install Ollama yourself instead"),
        element(
            "ol",
            element("li", "Open ", page, " and click Download for Windows."),
            element("li", "Open the downloaded file OllamaSetup.exe and click Install."),
            element("li", "Close the window of Ollama. You need no account there."),
            element("li", "Come back here and load this page again. It then offers the model."),
        ),
    )
