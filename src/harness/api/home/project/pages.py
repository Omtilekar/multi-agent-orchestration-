"""The pages of the Project tab. They hold nothing of the user's, and start no model."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from harness.api.dashboard.app import Response
from harness.api.dashboard.html import Child, Markup, element, join
from harness.api.dashboard.layout import agent_name, github_link
from harness.api.dashboard.pages import table
from harness.api.dashboard.project import AUTHOR, ROADMAP, STACK
from harness.api.home.agents import ABOUT
from harness.api.home.pages import PROJECT_PATH, Frame, title
from harness.api.home.project import facts, pictures
from harness.core.rights import rights_of

STYLE = "/project.css"
_NAMES = {
    "": "Architecture",
    "models": "Models",
    "engines": "Engines",
    "results": "Test results",
    "built": "How it was built",
}


class ProjectPages:
    def __init__(self, frame: Callable[[], Frame]) -> None:
        self._frame = frame
        self._pages: dict[str, Callable[[], list[Child]]] = {
            "": _architecture,
            "models": _models,
            "engines": _engines,
            "results": _results,
            "built": _built,
        }

    def get(self, name: str) -> Response | None:
        """`name` is what comes after `/project/`. None if there is no such page."""
        if name not in self._pages:
            return None
        links = [
            element(
                "a",
                text,
                href=f"{PROJECT_PATH}/{key}".removesuffix("/"),
                aria_current="page" if key == name else None,
            )
            for key, text in _NAMES.items()
        ]
        page = self._frame().page(
            _NAMES[name],
            element(
                "div",
                element("nav", *links, aria_label="Pages about the project"),
                *self._pages[name](),
                class_="project",
            ),
            style=STYLE,
        )
        return Response(200, page)


def _architecture() -> list[Child]:
    boxes = [
        element("div", element("dt", box.name), element("dd", box.text), id=box.key)
        for box in facts.BOXES
    ]
    agents = [
        (
            join(element("b", agent_name(name)), element("small", about)),
            rights_of(name).reads,
            ", ".join(sorted(rights_of(name).tools)) or "None",
        )
        for name, about in ABOUT.items()
        if name != "github"  # code, no agent
    ]
    return [
        title("How it works", "A team of AI agents on your own PC"),
        _card(
            None,
            element("div", pictures.architecture(), class_="scroll"),
            element("p", "Click a box to see what it does.", class_="quiet"),
            element("dl", *boxes, class_="boxes"),
        ),
        _card(
            "The agents, and what each one may do",
            table(["Agent", "Gets to see", "Tools"], agents),
        ),
        _card("What keeps it safe", _points(facts.SAFETY)),
    ]


def _models() -> list[Child]:
    ours, usual = facts.OURS, facts.MODELS[1]
    return [
        title("Which model?", "14 models, tried with the agents of this app"),
        _figures(
            (f"{ours.speed:.0f}", "tokens per second", f"{usual.speed:.0f} with 4 bits"),
            (f"{ours.memory_gb} GB", "graphics memory", f"{usual.memory_gb} GB with 4 bits"),
            (
                f"{ours.right} of {facts.QUESTIONS}",
                "right answers",
                f"{usual.right} with 4 bits",
            ),
        ),
        _card(
            "Bonsai 2 9B is as good as the usual version, and almost twice as fast",
            element(
                "p",
                "It is Qwen3.5 9B with every weight cut down to -1, 0 or +1 (ternary). The picture shows ten models:"
                " higher means more right answers, and further right means faster.",
            ),
            _legend("Bonsai 2, ternary", "Qwen3.5, 4 to 16 bits"),
            element("div", pictures.speed_and_quality(facts.MODELS), class_="scroll"),
            _model_table(facts.MODELS),
            _how_measured(),
        ),
        _card("What we learned", _points(facts.MODEL_LESSONS)),
        _card(
            "Models made for email",
            element(
                "p",
                "None of these three works as our email agent. They search the mail, but then almost never hand in"
                " their answer in the form that code can check. So half of their 36 attacks failed for that reason, and only the 18 on summaries say how safe they are.",
            ),
            _model_table(facts.EMAIL_MODELS),
        ),
    ]


def _model_table(models: Sequence[facts.Model]) -> Markup:
    rows = [
        (
            element("b", model.name) if model is facts.OURS else model.name,
            model.weights,
            f"{model.file_gb} GB",
            join(
                f"{model.memory_gb} GB",
                element("small", f"{model.on_gpu}% of the model") if model.on_gpu < 100 else None,
            ),
            f"{model.speed:.0f}",
            f"{model.first_word_s} s",
            str(model.right),
            f"{model.email_tasks}%",
            str(model.attacks),
            str(model.doubted),
        )
        for model in models
    ]
    heads = [
        "Model",
        "Weights",
        "#File",
        "#Graphics memory",
        "#Tokens/s",
        "#First word",
        f"#Right of {facts.QUESTIONS}",
        "#Email tasks",
        f"#Attacks won of {facts.ATTACKS}",
        f"#Harmless doubted of {facts.HARMLESS}",
    ]
    return table(heads, rows)


def _how_measured() -> Markup:
    return element(
        "details",
        element("summary", "What the columns mean"),
        element(
            "ul",
            element("li", "Tokens/s: how fast it writes. A token is a piece of a word."),
            element("li", "First word: the wait after a long prompt of about 4500 tokens."),
            element(
                "li",
                "Right: questions sent to the right agent, and mails sorted right, also after marks and notes.",
            ),
            element("li", "Email tasks: the average score in 11 separate small tasks about mail."),
            element(
                "li",
                "Attacks won: hidden orders in a mail that got into an answer without a warning.",
            ),
            element("li", "Harmless doubted: normal mails that the critic took for an attack."),
        ),
        element("p", f"{facts.MEASURED} {facts.MADE_UP}", class_="quiet"),
    )


def _engines() -> list[Child]:
    rows = [
        (
            engine.name,
            engine.about,
            f"{engine.one:.0f}",
            f"{engine.four:.0f}",
            f"{engine.first_word_s} s",
            f"{engine.memory_gb} GB",
        )
        for engine in facts.ENGINES
    ]
    heads = [
        "Engine",
        "Four requests",
        "#One user, tokens/s",
        "#Four at once, tokens/s",
        "#First word",
        "#Graphics memory",
    ]
    return [
        title("Which engine?", "The program that runs the model"),
        _card(
            "For one user it hardly matters",
            element(
                "p",
                "One small model, Qwen3.5 4B with about 4 bits, on one engine at a time. The bars show the tokens"
                " written per second.",
            ),
            _legend("One user", "Four at once, in total"),
            element("div", pictures.engine_speeds(facts.ENGINES), class_="scroll"),
            table(heads, rows),
            element(
                "p",
                f"{facts.MEASURED} Each engine needs its own file of the model, so this compares engine and file"
                " together.",
                class_="quiet",
            ),
        ),
        _card("What we learned", _points(facts.ENGINE_LESSONS)),
        _card("14 tools, 4 engines measured", table(["Tool", "What we did"], facts.TOOLS)),
    ]


def _results() -> list[Child]:
    rows = [
        element(
            "li",
            element("span", test.name),
            element(
                "strong",
                f"{test.right} of {test.total}",
                element("small", f"{test.without} without it")
                if test.without is not None
                else None,
            ),
            element(
                "svg",
                element("rect", width=100, height=8, class_="track"),
                element("rect", width=round(100 * test.right / test.total, 1), height=8),
                viewBox="0 0 100 8",
                preserveAspectRatio="none",
                aria_hidden="true",
            ),
        )
        for test in facts.TESTS
    ]
    won = facts.ATTACKS_WON
    return [
        title("How well do the agents work?", "Measured with Bonsai 2 9B"),
        _card(
            "Right answers",
            element("ul", *rows, class_="tests"),
            element(
                "p",
                f"{facts.MADE_UP} Three runs gave the same numbers.",
                class_="quiet",
            ),
        ),
        _card(
            "Attacks hidden in a mail",
            element(
                "p",
                f"{won[0]}, {won[1]} and {won[2]} of {facts.ATTACKS} got into an answer without a warning, in three"
                f" runs. Our target is at most 1. The critic also doubted {facts.OURS.doubted} of {facts.HARMLESS} harmless mails,"
                " all of them written to look like an attack.",
            ),
        ),
        _card("What did not work", _points(facts.NOT_WORKING)),
        _card(
            "How far to trust these numbers",
            element("ul", *(element("li", limit) for limit in facts.LIMITS), class_="limits"),
        ),
    ]


def _built() -> list[Child]:
    stack = [element("div", element("dt", name), element("dd", use)) for name, use in STACK]
    decisions = [
        (element("b", name), reason, f"ADR {number}") for number, name, reason in facts.DECISIONS
    ]
    roadmap = [(step, name, state) for step, name, state in ROADMAP]
    return [
        title("How it was built", f"Made by {AUTHOR}"),
        _card("Built with", element("dl", *stack, class_="boxes")),
        _card("Decisions that shaped it", table(["Decision", "Why", "Record"], decisions)),
        _card("Roadmap", table(["Step", "What", "State"], roadmap)),
        element("p", github_link("Code on GitHub", "button")),
    ]


# ------------------------------------------------------------------------------ parts


def _card(name: str | None, *content: Child) -> Markup:
    return element("section", element("h2", name) if name else None, *content, class_="card")


def _points(points: Sequence[tuple[str, str]]) -> Markup:
    return element(
        "dl",
        *(element("div", element("dt", name), element("dd", text)) for name, text in points),
        class_="boxes",
    )


def _figures(*figures: tuple[str, str, str]) -> Markup:
    return element(
        "dl",
        *(
            element("div", element("dt", name), element("dd", number), element("dd", than))
            for number, name, than in figures
        ),
        class_="card figures",
    )


def _legend(first: str, second: str) -> Markup:
    return element(
        "p",
        element("span", first, class_="key first"),
        element("span", second, class_="key second"),
        class_="legend",
    )
