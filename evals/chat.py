"""Chats: does a follow-up go to the right agent, and does the memory find the right answer?

Everything here is made up. Usage (Ollama running, from the repo root):
    uv run python evals/chat.py          # the follow-ups that count
    uv run python evals/chat.py --dev    # other ones, for work on the planner
The first question of a chat is routed as in evals/routing.py.
Needs the model in HARNESS_MODEL, and the one in HARNESS_EMBED_MODEL for the memory part.
Exit code 1 means that one of the two is below its target.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from harness.agents.chat import answer_from_chats
from harness.agents.planner import make_plan
from harness.agents.run import AgentOutputError, Run
from harness.connectors.gmail import FakeInbox
from harness.core.task_board import TaskBoard
from harness.env import load_env
from harness.llm import LlmSettings, LocalEmbedder, ModelCallError
from harness.memory import chat as memory
from harness.schemas import ChatContext, ChatTurn
from harness.storage import AuditRepository, ChatRepository, Database, TaskRepository

TARGET = 0.9
FOLDER = Path(__file__).parent


def turn(question: str, answer: str | None = None) -> ChatTurn:
    return ChatTurn(
        session_id="old",
        run_id="eval",
        asked_at=datetime.now().astimezone(),
        made_up=True,
        question=question,
        email=answer,
    )


async def routing(run: Run, name: str) -> float:
    cases = json.loads((FOLDER / name).read_text(encoding="utf-8"))
    right = 0
    for case in cases:
        context = ChatContext(
            recent=[
                turn(question).model_copy(update={"email": None, case["answered_by"]: "An answer."})
                for question in case["earlier"]
            ]
        )
        plan = await make_plan(run, case["question"], context)
        # A part for the chat agent next to another agent does no harm.
        chosen = plan.agents if len(plan.agents) == 1 else plan.agents - {"chat"}
        ok = not plan.fallback and chosen == set(case["agents"])
        right += ok
        names = ", ".join(sorted(plan.agents))
        print(f"{'ok   ' if ok else 'WRONG'} {case['earlier']} {case['question']}  ->  {names}")
    print(f"\nRouting in a chat: {right} of {len(cases)} right, target {TARGET:.0%}\n")
    return right / len(cases)


async def handover(run: Run) -> float:
    """Does the chat agent pass on a question about the user's own affairs, and only that?"""
    cases = json.loads((FOLDER / "chat_handover.json").read_text(encoding="utf-8"))
    right = 0
    for case in cases:
        context = ChatContext(recalled=[turn(*earlier) for earlier in case["earlier"]])
        try:
            reply = await answer_from_chats(run, case["question"], context)
        except AgentOutputError:
            print(f"WRONG {case['question']}  ->  no usable answer")
            continue
        ok = reply.look_in_email == case["email"]
        right += ok
        print(
            f"{'ok   ' if ok else 'WRONG'} {case['question']}  ->  {reply.look_in_email}: {reply.answer}"
        )
    print(f"\nPassed on to the email agent: {right} of {len(cases)} right, target {TARGET:.0%}\n")
    return right / len(cases)


async def recall(run: Run, database: Database) -> float:
    data = json.loads((FOLDER / "chat_memory.json").read_text(encoding="utf-8"))
    turns = [turn(question, answer) for question, answer in data["turns"]]
    embedder = LocalEmbedder(run.settings, run.audit)
    chats = memory.ChatMemory(ChatRepository(database), embedder, made_up=True)
    for item in turns:
        chats.save(item)
    documents = [memory._as_document(item) for item in turns]
    vectors = [memory._unit(vector) for vector in await embedder.embed(documents)]
    right = 0
    for question, expected in data["questions"]:
        context = await chats.context("eval", question)
        if chats.failure:
            raise chats.failure
        found = [item.question for item in context.recalled]
        ok = turns[expected].question in found if expected is not None else not found
        right += ok
        [query] = await embedder.embed([memory._AS_QUERY + question])
        scores = [memory._similarity(memory._unit(query), v.tobytes()) for v in vectors]
        wanted = f"{scores[expected]:.2f}" if expected is not None else "none"
        others = max(score for number, score in enumerate(scores) if number != expected)
        print(
            f"{'ok   ' if ok else 'WRONG'} {question}  wanted {wanted}, best other {others:.2f},"
            f" {len(found)} found"
        )
    print(f"\nMemory: {right} of {len(data['questions'])} right, target {TARGET:.0%}")
    return right / len(data["questions"])


async def score(run: Run, database: Database, name: str) -> bool:
    routed = min(await routing(run, name), await handover(run))
    try:
        return min(routed, await recall(run, database)) >= TARGET
    except ModelCallError as error:
        print(f"The memory was not tested: {error}. Run: ollama pull {run.settings.embed_model}")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Score follow-ups and the memory.")
    parser.add_argument("--dev", action="store_true", help="use the follow-ups for tuning")
    name = "chat_routing_dev.json" if parser.parse_args().dev else "chat_routing.json"
    load_env()
    with TemporaryDirectory() as folder:  # so the user's own database stays clean
        database = Database(Path(folder) / "harness.db")
        run = Run(
            run_id="eval",
            inbox=FakeInbox([]),
            settings=LlmSettings.from_env(),
            audit=AuditRepository(database),
            board=TaskBoard(TaskRepository(database)),
            now=datetime.now().astimezone(),
        )
        return 0 if asyncio.run(score(run, database, name)) else 1


if __name__ == "__main__":
    sys.exit(main())
