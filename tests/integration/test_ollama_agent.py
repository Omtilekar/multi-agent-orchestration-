"""Manual check against real Ollama: put HARNESS_MODEL in .env, then `uv run pytest -m ollama`."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from pathlib import Path

import pytest
from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

from harness.env import load_env
from harness.llm import LlmSettings, LocalLlm, run_context
from harness.schemas import ModelCallStatus
from harness.storage import AuditRepository, Database


@pytest.mark.ollama
def test_two_parallel_agents_answer_one_after_the_other(tmp_path: Path) -> None:
    load_env()
    audit = AuditRepository(Database(tmp_path / "harness.db"))

    async def ask(name: str) -> str:
        agent = LlmAgent(name=name, model=LocalLlm(LlmSettings.from_env(), audit))
        runner = InMemoryRunner(agent=agent, app_name="test")
        session = await runner.session_service.create_session(app_name="test", user_id="u")
        question = types.Content(role="user", parts=[types.Part(text="What is 2 + 3?")])
        answer = ""
        async for event in runner.run_async(
            user_id="u", session_id=session.id, new_message=question
        ):
            if event.is_final_response() and event.content:
                answer = "".join(part.text or "" for part in event.content.parts or [])
        return answer

    async def scenario() -> list[str]:
        with run_context("run-1"):
            return await asyncio.gather(ask("first"), ask("second"))

    answers = asyncio.run(scenario())
    assert all("5" in answer for answer in answers), answers
    first, second = audit.model_calls("run-1")
    assert first.status == second.status == ModelCallStatus.OK
    second_started = second.finished_at - timedelta(seconds=second.duration_s)
    assert second_started >= first.finished_at - timedelta(milliseconds=50)
    assert first.output_tokens
