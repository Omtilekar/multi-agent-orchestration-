"""Does the planner pick the right agents? Every question here is made up.

Usage (Ollama running, from the repo root):
    uv run python evals/routing.py          # the 30 questions of the M2 target
    uv run python evals/routing.py --dev    # the other questions, for work on the planner's prompt

Change the prompt only by what `--dev` shows. Else the score on the 30 questions says nothing about new ones.
Reads no mail and no news: only the planner runs. Exit code 1 means below the target.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from harness.agents.planner import make_plan
from harness.agents.run import Run
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings
from harness.schemas import Plan
from harness.storage import AuditRepository, Database, TaskRepository

TARGET = 0.9
FOLDER = Path(__file__).parent


async def ask_all(questions: list[str], run: Run) -> list[tuple[Plan, float]]:
    results = []
    for question in questions:
        started = time.perf_counter()
        plan = await make_plan(run, question)
        results.append((plan, time.perf_counter() - started))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Score the planner's choice of agents.")
    parser.add_argument("--dev", action="store_true", help="use the questions for tuning")
    name = "routing_dev.json" if parser.parse_args().dev else "routing.json"
    cases = json.loads((FOLDER / name).read_text(encoding="utf-8"))
    load_env()
    settings = LlmSettings.from_env()
    with TemporaryDirectory() as folder:  # so the user's own database stays clean
        database = Database(Path(folder) / "harness.db")
        run = Run(
            run_id="eval",
            inbox=FakeInbox([]),
            settings=settings,
            audit=AuditRepository(database),
            board=TaskBoard(TaskRepository(database)),
            now=datetime.now().astimezone(),
        )
        results = asyncio.run(ask_all([case["question"] for case in cases], run))

    right = 0
    for case, (plan, seconds) in zip(cases, results, strict=True):
        # A fallback is no choice of the planner, so it never counts as right.
        ok = not plan.fallback and plan.agents == set(case["agents"])
        right += ok
        chosen = "no usable plan" if plan.fallback else ", ".join(sorted(plan.agents)) or "nobody"
        print(f"{'ok   ' if ok else 'WRONG'} {seconds:5.1f} s  {case['question']}  ->  {chosen}")
        if not ok:
            print(f"               expected: {', '.join(case['agents']) or 'nobody'}")
        if len(plan.steps) > 1:
            for step in plan.steps:
                print(f"               {step.agent}: {step.question}")
        if plan.not_covered:
            print(f"               not covered: {plan.not_covered}")
    share = right / len(cases)
    times = sorted(seconds for _, seconds in results)
    print(f"\n{settings.model}: {right} of {len(cases)} right ({share:.0%}), target {TARGET:.0%}")
    print(f"Median {times[len(times) // 2]:.1f} s per question")
    return 0 if share >= TARGET else 1


if __name__ == "__main__":
    sys.exit(main())
