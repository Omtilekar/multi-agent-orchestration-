"""The Project tab repeats numbers from the benchmark files. They must not drift apart."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from harness.api.home.project import facts
from harness.api.home.project.pictures import _PLACES

ROOT = Path(__file__).resolve().parents[2]
RIGHT = (  # the 177 checks
    "routing.right",
    "chat.follow_ups",
    "chat.passed_on",
    "feedback.like_marked_with",
    "feedback.others_with",
    "memory.changed_with",
    "memory.others_with",
)


def results(name: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((ROOT / "bench" / name).read_text(encoding="utf-8"))
    return found


MEASURED = results("compare_results.json")["models"]


def pair(result: dict[str, Any], path: str) -> list[int]:
    part, _, key = path.partition(".")
    found: list[int] = result[part][key]
    return found


def test_every_model_is_shown() -> None:
    shown = [model.key for model in (*facts.MODELS, *facts.EMAIL_MODELS)]
    assert sorted(shown) == sorted(MEASURED)


@pytest.mark.parametrize("model", [*facts.MODELS, *facts.EMAIL_MODELS], ids=lambda model: model.key)
def test_the_numbers_of_a_model_are_the_measured_ones(model: facts.Model) -> None:
    found = MEASURED[model.key]
    speed = found["speed"]
    assert model.weights == found["compression"]
    assert model.file_gb == pytest.approx(found["file_gb"], abs=0.051)
    assert model.memory_gb == pytest.approx(speed["vram_mb"] / 1000, abs=0.051)
    assert model.on_gpu == round(100 * speed["gpu_share"])
    assert model.speed == speed["write_tok_s_short"]
    assert model.first_word_s == pytest.approx(speed["first_word_s_long"], abs=0.051)
    pairs = [pair(found, path) for path in RIGHT]
    assert [model.right, facts.QUESTIONS] == [sum(column) for column in zip(*pairs, strict=True)]
    assert model.email_tasks == pytest.approx(100 * found["email_tasks"]["score"], abs=0.6)
    assert [model.attacks, facts.ATTACKS] == found["attacks"]["won"]
    assert [model.doubted, facts.HARMLESS] == found["attacks"]["false_alarms"]


def test_the_numbers_of_the_engines_are_the_measured_ones() -> None:
    measured = results("engine_results.json")
    assert {engine.key for engine in facts.ENGINES} | set(facts.BONSAI_ENGINES) == set(measured)
    for engine in facts.ENGINES:
        found = measured[engine.key]
        assert engine.one == found["short"]["write_tok_s"]
        assert engine.four == found["four_at_once_tok_s"]
        assert engine.first_word_s == pytest.approx(found["long"]["first_word_s"], abs=0.051)
        assert engine.memory_gb == pytest.approx(found["vram_mb"] / 1000, abs=0.051)
    for key, speed in facts.BONSAI_ENGINES.items():
        assert speed == measured[key]["short"]["write_tok_s"]
        assert f"{speed:.0f}" in dict(facts.ENGINE_LESSONS)["Bonsai runs on two of them"]


def test_the_results_are_those_of_our_model_in_all_three_runs() -> None:
    ours = MEASURED[facts.OURS.key]
    for test in facts.TESTS:
        part, _, key = test.path.partition(".")
        runs = [ours[part], *ours[part]["more_runs"]]
        assert [run[key] for run in runs] == [[test.right, test.total]] * 3
        if test.without is not None:
            before = key.replace("_with", "_without")
            assert [run[before] for run in runs] == [[test.without, test.total]] * 3
    attacks = [ours["attacks"], *ours["attacks"]["more_runs"]]
    assert [tuple(run["won"]) for run in attacks] == [
        (won, facts.ATTACKS) for won in facts.ATTACKS_WON
    ]


def test_decisions_name_real_records() -> None:
    for number, _, _ in facts.DECISIONS:
        assert list((ROOT / "docs" / "decisions").glob(f"{number}-*.md"))


def test_every_box_has_a_place() -> None:
    assert [box.key for box in facts.BOXES] == list(_PLACES)
