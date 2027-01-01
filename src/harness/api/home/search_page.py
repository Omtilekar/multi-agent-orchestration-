"""The Search page: a question in the user's own words, the answer, and what it comes from."""

from __future__ import annotations

from harness.agents.search import DOUBTFUL_NOTE, NOTHING_FITS
from harness.api.dashboard.html import Child, Markup, element
from harness.api.home.finder import Finder, Search
from harness.api.home.pages import RELOAD_WHILE_BUSY_S, SEARCH_PATH, Frame, title
from harness.api.home.parts import moment
from harness.llm.setup import Stage, State
from harness.memory.people import split_sender
from harness.memory.search import DAY_CHOICES
from harness.schemas import MAX_GOAL_CHARS
from harness.schemas.search import FoundPassage, SearchSource

PATH = SEARCH_PATH
_PERIODS = {30: "The last 30 days", 90: "The last 3 months", 365: "The last year"}
_NAMES = {SearchSource.MAIL: "Mail", SearchSource.SLACK: "Slack", SearchSource.NOTE: "Your note"}
_COUNTED = {
    SearchSource.MAIL: ("mail", "mails"),
    SearchSource.SLACK: ("day of a Slack conversation", "days of Slack conversations"),
    SearchSource.NOTE: ("note", "notes"),
}
_READING = {
    SearchSource.MAIL: "your mail",
    SearchSource.SLACK: "Slack",
    SearchSource.NOTE: "your notes",
}


def read_days(text: str) -> int | None:
    return int(text) if text in map(str, DAY_CHOICES) else None


def search_page(frame: Frame, finder: Finder, model: State | None) -> str:
    """`model` is the state of the small model that turns text into numbers. None if nobody looks after it."""
    busy = finder.search is not None and finder.search.answer.busy
    return frame.page(
        "Search",
        *search_content(frame, finder, model),
        # Not otherwise: a reload would lose what the user is typing.
        reload_after=RELOAD_WHILE_BUSY_S if busy else None,
    )


def search_content(frame: Frame, finder: Finder, model: State | None) -> list[Child]:
    if not finder.index.days:
        return [title("Search"), _off_card()]
    search = finder.search
    return [
        title("Search", "Mail, Slack and your notes"),
        element(
            "form",
            element(
                "input",
                type="text",  # a search field would offer earlier questions
                name="question",
                value=search.question if search else None,
                maxlength=MAX_GOAL_CHARS,
                required="",
                placeholder="Ask in your own words, such as: when does my lease end?",
                aria_label="Your question",
                autocomplete="off",
                spellcheck="false",  # some browsers send the text away to check it
            ),
            element("button", "Search", type="submit", class_="primary"),
            method="post",
            action=PATH,
            class_="wish ask",
        ),
        *(_result(frame, search) if search else []),
        _model_card(model),
        _status(frame, finder, model is not None and model.stage is Stage.NO_MODEL),
    ]


def _result(frame: Frame, search: Search) -> list[Child]:
    slot, found = search.answer, search.found
    if slot.problem:
        return [element("section", element("p", slot.problem, class_="problem"), class_="card")]
    if found is None:
        return [element("p", "Searching...", class_="working")]
    if not found.passages:
        text = "Nothing fits this question. Try other words, or a longer time below."
        return [element("section", element("p", text), class_="card")]
    answer = slot.value
    if answer is None:
        said = [element("p", "Reading what was found...", class_="working")]
    elif answer.text:
        said = [element("p", answer.text)]
    else:
        said = [element("p", NOTHING_FITS)]
    if answer:
        said += [element("p", warning, class_="problem") for warning in answer.warnings]
    if found.problems:
        said.append(element("p", "Not everything could be read again just now.", class_="problem"))
    doubtful = answer.doubtful if answer else []
    used = answer.used if answer else []
    others = [number for number in range(len(found.passages)) if number not in used]

    def shown(numbers: list[int]) -> list[Markup]:
        return [_passage(frame, found.passages[n], n in doubtful) for n in numbers]

    return [
        element("section", element("h2", "Answer"), *said, class_="card found"),
        element("h2", "Where it comes from", class_="group") if used else None,
        element("div", *shown(used), class_="columns") if used else None,
        element("h2", "Also found" if used else "What fits best", class_="group")
        if others
        else None,
        element("div", *shown(others), class_="columns") if others else None,
    ]


def _passage(frame: Frame, passage: FoundPassage, doubtful: bool) -> Markup:
    name, address = split_sender(passage.author)
    is_note = passage.source is SearchSource.NOTE  # its title says so
    details = ["" if is_note else _NAMES[passage.source], name or address]
    details.append(moment(passage.happened_at, frame.now))
    email = passage.email
    return element(
        "section",
        element("h2", passage.title or "No subject"),
        element("p", ", ".join(filter(None, details)), class_="quiet"),
        element("p", passage.text, class_="excerpt"),
        element("p", DOUBTFUL_NOTE, class_="problem") if doubtful else None,
        element(
            "a",
            "Open this mail",
            href=f"/mail/{frame.desk.key(email.id)}?from=search",
            class_="more",
        )
        if email
        else None,
        class_="card",
    )


def _status(frame: Frame, finder: Finder, no_model: bool) -> Markup:
    slot, progress = finder.indexing, finder.progress
    counts = finder.index.counts()
    parts = [
        f"{count} {_COUNTED[source][count != 1]}"
        for source in SearchSource
        if (count := counts.get(source, 0))
    ]
    content: list[Child] = [
        element("h2", "What can be found"),
        element("p", f"{', '.join(parts)}." if parts else "Nothing yet."),
    ]
    if slot.busy:
        doing = "Getting ready"
        if progress.source:
            doing = f"Reading {_READING[progress.source]}"
        if progress.total:
            doing += f": {progress.done} of {progress.total}"
        content.append(
            element(
                "p",
                f"{doing}. You can search already. ",
                element("a", "Look again", href=PATH),
                class_="working",
            )
        )
    elif slot.problem and not no_model:  # that is said above
        content.append(element("p", f"Not up to date. {slot.problem}", class_="problem"))
    for source, error in progress.problems.items():
        text = f"{_NAMES[source]} is not up to date. {frame.desk.explain(error)}"
        content.append(element("p", text, class_="problem"))
    content.append(
        element(
            "details",
            element("summary", "Change the time, or switch search off"),
            _days_form(finder.index.days, "Save"),
            element(
                "form",
                element("p", "This also deletes everything that was saved for the search."),
                element("button", "Switch search off", type="submit"),
                method="post",
                action=f"{PATH}/off",
            ),
        )
    )
    return element("section", *content, class_="card this-app search-status")


def _off_card() -> Markup:
    return element(
        "section",
        element("h2", "Ask your own mail, Slack and notes"),
        element(
            "p",
            "Type a question such as “When does my lease end?”, and get an answer with its sources. It works by meaning, so you do"
            " not need the exact words.",
        ),
        element(
            "p",
            "For that, the app reads your mail (not adverts) and Slack of the time below, once, and then what is new. It does not"
            " keep their text: only numbers that stand for the meaning and the words, and only on this PC.",
        ),
        _days_form(90, "Switch search on"),
        element(
            "p",
            "If it is missing, a small AI model for this is downloaded (about 270 MB). A year of mail can take an hour or more"
            " the first time, in the background.",
            class_="quiet",
        ),
        class_="card account",
    )


def _days_form(chosen: int, button: str) -> Markup:
    return element(
        "form",
        element("label", "How far back?", for_="days"),
        element(
            "select",
            *(
                element("option", text, value=days, selected="" if days == chosen else None)
                for days, text in _PERIODS.items()
            ),
            id="days",
            name="days",
        ),
        element("div", element("button", button, type="submit", class_="primary"), class_="end"),
        method="post",
        action=f"{PATH}/on",
        class_="settings",
    )


def _model_card(model: State | None) -> Markup | None:
    if model is None or model.stage is not Stage.NO_MODEL:
        return None
    if model.doing:
        text = model.doing if model.percent is None else f"{model.doing} ({model.percent}%)"
        return element("p", f"{text}. ", element("a", "Look again", href=PATH), class_="notice")
    return element(
        "section",
        element("p", model.problem or "The small AI model for the search is missing."),
        element(
            "form",
            element("button", "Download it (about 270 MB)", type="submit", class_="primary"),
            method="post",
            action=f"{PATH}/download",
        ),
        class_="card",
    )
