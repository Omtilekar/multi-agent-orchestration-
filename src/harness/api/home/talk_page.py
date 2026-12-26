"""The Talk page: ask by voice, hear the answer, and read it too."""

from __future__ import annotations

from harness.api.dashboard.html import Child, Markup, element
from harness.api.home.pages import RELOAD_WHILE_BUSY_S, TALK_PATH, Frame, title
from harness.api.home.talker import Stage, Talk, Talker
from harness.schemas import MAX_GOAL_CHARS
from harness.voice.models import DOWNLOAD_MB, VoiceState

PATH = TALK_PATH
_WAITING = {
    Stage.LISTENING: "Listening. Speak after the tone, and pause when you are done.",
    Stage.UNDERSTANDING: "Working out what you said...",
    Stage.THINKING: "Asking the agents...",
    Stage.SPEAKING: "Reading the answer aloud.",
}


def talk_page(frame: Frame, talker: Talker) -> str:
    state = talker.models
    busy = talker.busy or state.percent is not None  # first, or a part that ends now would not show
    if not state.ready:
        content: list[Child] = [title("Talk"), _off_card(state)]
    else:
        content = [
            title("Talk", "Ask aloud, and hear the answer"),
            *(_talk(talker.talk) if talker.talk else []),
            None if talker.busy else _ask_card(talker.talk),
            _about(),
        ]
    # Not otherwise: a reload would lose what the user is typing.
    return frame.page("Talk", *content, reload_after=RELOAD_WHILE_BUSY_S if busy else None)


def _button(text: str, action: str, primary: bool = False) -> Markup:
    return element(
        "form",
        element("button", text, type="submit", class_="primary" if primary else None),
        method="post",
        action=f"{PATH}/{action}",
    )


def _talk(talk: Talk) -> list[Child]:
    busy, parts = talk.answer.busy, list[Child]()
    if talk.question:
        parts.append(element("p", f"“{talk.question}”", class_="asked"))
    if talk.said:
        parts += [element("p", line) for line in talk.said.lines]
    if talk.problem or talk.answer.problem:
        text = talk.problem or talk.answer.problem
        parts.append(element("p", text, class_="problem", role="alert"))
    buttons: list[Child] = []
    if busy:
        parts.append(element("p", _WAITING[talk.stage], class_="working", role="status"))
        if talk.stage is Stage.LISTENING:
            buttons.append(_button("I am done", "done", primary=True))
        buttons.append(_button("Stop", "stop"))
    elif talk.said:
        buttons.append(_button("Read it again", "again"))
    if buttons:
        parts.append(element("div", *buttons, class_="buttons"))
    sources = talk.said.sources if talk.said else []
    if sources:
        rows = [element("li", source) for source in sources]
        parts.append(
            element("details", element("summary", "Where it comes from"), element("ul", *rows))
        )
    return [element("section", *parts, class_="card found")]


def _ask_card(talk: Talk | None) -> Markup:
    return element(
        "section",
        element(
            "div",
            _button("Ask by voice", "listen", primary=True),
            _button("Read me my briefing", "briefing"),
            class_="buttons",
        ),
        element(
            "form",
            element(
                "input",
                type="text",
                name="question",
                value=talk.question if talk else None,
                maxlength=MAX_GOAL_CHARS,
                required="",
                placeholder="Or type it, or correct what was misheard",
                aria_label="Your question",
                autocomplete="off",
                spellcheck="false",  # some browsers send the text away to check it
            ),
            element("button", "Ask", type="submit"),
            method="post",
            action=PATH,
            class_="wish",
        ),
        class_="card talk",
    )


def _about() -> Markup:
    return element(
        "details",
        element("summary", "About the voice"),
        element(
            "p",
            "The microphone is on only after you click Ask by voice, until you pause, and for half a minute at most. The sound stays in the"
            " memory of this PC and is never saved. Anyone near you can hear the answer.",
        ),
        element("p", "It understands and speaks English.", class_="quiet"),
        element(
            "p",
            "Speech is recognized by NVIDIA Parakeet (license CC BY 4.0) and spoken by Supertonic (license OpenRAIL-M).",
            class_="quiet",
        ),
        element(
            "p",
            "Switching voice off deletes these speech models from this PC.",
            class_="quiet",
        ),
        _button("Switch voice off", "off"),
        class_="about",
    )


def _off_card(state: VoiceState) -> Markup:
    if state.percent is not None:
        return element(
            "section",
            element("p", "Downloading the speech models...", class_="working", role="status"),
            element("progress", max=100, value=state.percent, aria_label="Download so far"),
            element("p", "You can use the other pages meanwhile.", class_="quiet"),
            _button("Cancel", "off"),
            class_="card engine",
        )
    return element(
        "section",
        element("h2", "Talk to your day"),
        element(
            "p",
            "Ask a question such as “What needs my attention?” with your voice, or have your briefing read to you.",
        ),
        element(
            "p",
            "Your voice is turned into text on this PC, and so is the answer into speech. No sound is saved, and none leaves this PC.",
        ),
        element("p", state.problem, class_="problem", role="alert") if state.problem else None,
        _button(f"Switch voice on (downloads {DOWNLOAD_MB:.0f} MB)", "on", primary=True),
        element(
            "p",
            "The speech models come from huggingface.co. They are for English.",
            class_="quiet",
        ),
        class_="card account",
    )
