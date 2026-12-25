"""The eval questions themselves. How well the model does on them is measured by evals/routing.py."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from harness.schemas import Specialist

EVALS = Path(__file__).parents[2] / "evals"


def test_the_target_has_40_questions_of_every_kind() -> None:
    cases = json.loads((EVALS / "routing.json").read_text(encoding="utf-8"))
    assert len(cases) == 40
    kinds = Counter(tuple(case["agents"]) for case in cases)
    assert set(kinds) >= {("email",), ("news",), ("slack",), ("email", "news"), ()}
    assert min(kinds["email",], kinds["news",], kinds["slack",], kinds["email", "news"]) >= 5


def test_the_questions_for_tuning_are_other_ones() -> None:
    target, tuning = (
        json.loads((EVALS / name).read_text(encoding="utf-8"))
        for name in ("routing.json", "routing_dev.json")
    )
    assert not {c["question"] for c in target} & {c["question"] for c in tuning}
    assert {agent for case in target + tuning for agent in case["agents"]} <= set(Specialist)
