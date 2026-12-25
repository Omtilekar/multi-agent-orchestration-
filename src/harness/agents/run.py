"""What every agent of a run shares, and how one agent is asked one thing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.run_config import RunConfig
from google.adk.apps import App
from google.adk.runners import InMemoryRunner
from google.adk.workflow import Workflow
from google.genai import types
from pydantic import BaseModel

from harness.connectors.gmail import Inbox
from harness.connectors.slack import Workspace
from harness.core.audit import AuditPlugin, save_critic_flag
from harness.core.task_board import TaskBoard
from harness.llm import LlmSettings, LocalLlm
from harness.schemas import CriticFlag, CriticFlagKind, Task, TaskStatus
from harness.storage import AuditRepository

MAX_MODEL_CALLS = 6  # per question to an agent; a small model can repeat a tool call forever

_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")


class AgentOutputError(Exception):
    """An agent gave no usable answer. The message may be shown, so keep email text out of it."""


@dataclass
class Run:
    """`now` must carry the user's time zone."""

    run_id: str
    inbox: Inbox
    settings: LlmSettings
    audit: AuditRepository
    board: TaskBoard
    now: datetime
    workspace: Workspace | None = None
    """None if the user has not connected Slack."""
    _open: dict[str, Task] = field(default_factory=dict, init=False)

    def begin(self, agent: str, goal: str) -> None:
        """Put a task on the board and start it, unless the agent already has one open."""
        if agent not in self._open:
            task = self.board.add(self.run_id, agent, goal)
            self.board.start(task.id)
            self._open[agent] = task

    def end(self, agent: str, status: TaskStatus, error_type: str | None = None) -> None:
        self.board.finish(self._open.pop(agent).id, status, error_type)

    def end_all(self, status: TaskStatus, error_type: str | None = None) -> None:
        for agent in list(self._open):
            self.end(agent, status, error_type)

    def flag(self, kind: CriticFlagKind, detail: str, email_id: str | None = None) -> None:
        """Record what the critic found. `detail` must be in our own words, without email text."""
        flag = CriticFlag(run_id=self.run_id, kind=kind, detail=detail, email_id=email_id)
        save_critic_flag(self.audit, flag)

    def agent(
        self,
        name: str,
        instruction: str,
        output: type[BaseModel],
        max_output_tokens: int,
        tools: list[Any] | None = None,
    ) -> LlmAgent:
        """`tools` is the allow-list: never add a tool that changes anything."""
        return LlmAgent(
            name=name,
            model=LocalLlm(self.settings, self.audit),
            instruction=lambda _: instruction,  # as it is: ADK would fill in {braces} in a string
            tools=tools or [],
            output_schema=output,
            generate_content_config=types.GenerateContentConfig(
                temperature=0, max_output_tokens=max_output_tokens
            ),
        )

    async def ask(self, root: LlmAgent | Workflow, message: str) -> str:
        """Run in a new session, so nothing of earlier answers fills the context. Returns the answer,
        without the code fence that models like to put around JSON."""
        app = App(name="harness", root_agent=root, plugins=[AuditPlugin(self.audit)])
        runner = InMemoryRunner(app=app)  # emails stay in memory and are gone after the run
        text = ""
        try:
            session = await runner.session_service.create_session(app_name=app.name, user_id="user")
            async for event in runner.run_async(
                user_id="user",
                session_id=session.id,
                new_message=types.Content(role="user", parts=[types.Part(text=message)]),
                run_config=RunConfig(max_llm_calls=MAX_MODEL_CALLS),
            ):
                if event.is_final_response():
                    parts = event.content.parts if event.content else None
                    text = "".join(part.text or "" for part in parts or [] if not part.thought)
        finally:
            await runner.close()
        return _FENCE.sub("", text)
