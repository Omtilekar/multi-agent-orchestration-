"""The switch between the simple and the technical mode, and the options that only the technical one has."""

from __future__ import annotations

from collections.abc import Mapping

from pydantic import ValidationError

from harness.api.dashboard.html import Markup, element
from harness.llm import LlmSettings
from harness.schemas import CONTEXT_CHOICES, TechnicalSettings

MODE_PATH = "/profile/mode"
OPTIONS_PATH = "/profile/options"


def with_options(settings: LlmSettings, technical: TechnicalSettings) -> LlmSettings:
    """What the next run uses: the settings of the installation, with what the user chose on top."""
    if not technical.on:
        return settings
    chosen = technical.model_dump(include={"think", "num_ctx"}, exclude_none=True)
    return LlmSettings(**{**settings.model_dump(), **chosen})


def read_options(form: Mapping[str, str], settings: LlmSettings) -> TechnicalSettings | None:
    """None if the form holds something that the page does not offer. What is the same as in `settings`, those
    of the installation, is not saved, so that a later change there still counts."""
    length, think = form.get("num_ctx", ""), "think" in form
    try:
        return TechnicalSettings(
            on=True,
            think=None if think == settings.think else think,
            # Empty is the length in `.env`, if that is not one of the choices.
            num_ctx=None if length in ("", str(settings.num_ctx)) else int(length),
        )
    except (ValueError, ValidationError):
        return None


def mode_card(technical: TechnicalSettings) -> Markup:
    if technical.on:
        now = "You see the technical mode: also what the AI agents do, and more options for the AI."
        button = "Switch to simple"
    else:
        now = (
            "You see the simple mode. The technical mode also shows what each AI agent does, step by step,"
            " and has more options for the AI. You can switch back at any time."
        )
        button = "Switch to technical"
    return element(
        "section",
        element("h2", "Simple or technical"),
        element("p", now),
        element(
            "form",
            None if technical.on else element("input", type="hidden", name="on", value="on"),
            element("button", button, type="submit"),
            method="post",
            action=MODE_PATH,
        ),
        class_="card",
        id="mode",
    )


def options_card(settings: LlmSettings, technical: TechnicalSettings) -> Markup:
    """`settings` are those of the installation."""
    now = with_options(settings, technical)
    lengths = {str(tokens): f"{tokens:,} tokens" for tokens in CONTEXT_CHOICES}
    if settings.num_ctx not in CONTEXT_CHOICES:
        lengths = {"": f"{settings.num_ctx:,} tokens, as in .env", **lengths}
    chosen = str(now.num_ctx) if now.num_ctx in CONTEXT_CHOICES else ""
    return element(
        "section",
        element("h2", "AI options"),
        element(
            "dl",
            element("dt", "Model"),
            element("dd", element("code", now.model.removeprefix("ollama_chat/"))),
            element("dt", "Ollama"),
            element("dd", element("code", now.api_base)),
            class_="facts",
        ),
        element(
            "form",
            element("label", "Context length", for_="num_ctx"),
            element(
                "select",
                *(
                    element("option", text, value=value, selected="" if value == chosen else None)
                    for value, text in lengths.items()
                ),
                id="num_ctx",
                name="num_ctx",
            ),
            element(
                "p",
                "More tokens let the agents read more mail at once. They also need more graphics memory, and"
                " without enough of it the AI gets much slower.",
                class_="quiet",
            ),
            element(
                "label",
                element(
                    "input",
                    type="checkbox",
                    name="think",
                    value="on",
                    checked="" if now.think else None,
                ),
                "Let the model think before it answers",
                class_="check",
            ),
            element(
                "p",
                "Only for models that can. Much slower. Not used for the summaries of AI news.",
                class_="quiet",
            ),
            element("div", element("button", "Save options", type="submit"), class_="end"),
            method="post",
            action=OPTIONS_PATH,
            class_="settings",
        ),
        class_="card",
        id="options",
    )
