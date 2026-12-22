"""Manual check against real Ollama: put HARNESS_MODEL in .env, then `uv run pytest -m ollama`."""

from __future__ import annotations

import asyncio

import pytest
from google.adk.agents import LlmAgent
from google.adk.runners import InMemoryRunner
from google.genai import types

from harness.env import load_env
from harness.llm import LlmSettings, LocalLlm
from harness.schemas import ModelCallRecord, ModelCallStatus


class ListRecorder:
    def __init__(self) -> None:
        self.calls: list[ModelCallRecord] = []

    def record(self, call: ModelCallRecord) -> None:
        self.calls.append(call)


@pytest.mark.ollama
def test_two_parallel_agents_answer_one_after_the_other() -> None:
    load_env()
    recorder = ListRecorder()

    async def ask(name: str) -> str:
        agent = LlmAgent(name=name, model=LocalLlm(LlmSettings.from_env(), recorder))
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
        return await asyncio.gather(ask("first"), ask("second"))

    answers = asyncio.run(scenario())
    assert all("5" in answer for answer in answers)
    first, second = recorder.calls
    assert first.status == second.status == ModelCallStatus.OK
    assert second.queue_wait_s >= first.duration_s * 0.9
    assert first.output_tokens
