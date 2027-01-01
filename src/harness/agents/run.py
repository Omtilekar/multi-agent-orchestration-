"""What every agent of a run shares, and how one agent is asked one thing."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from google.adk.agents import LlmAgent
from google.adk.agents.invocation_context import LlmCallsLimitExceededError
from google.adk.agents.run_config import RunConfig
from google.adk.apps import App
from google.adk.runners import InMemoryRunner
from google.adk.workflow import Workflow
from google.genai import types
from pydantic import BaseModel, ValidationError

from harness.connectors.gmail import Inbox
from harness.connectors.slack import Workspace
from harness.core.answers import LINKS_NOTE, without_links
from harness.core.audit import AuditPlugin, save_critic_flag
from harness.core.guard import MAX_MODEL_CALLS, Budget, GuardPlugin
from harness.core.rights import require_rights
from harness.core.task_board import TaskBoard
from harness.core.tracing import Step, begin, turn
from harness.llm import LlmSettings, LocalLlm, ModelCallError, RunLimitError, settings_for
from harness.schemas import CriticFlag, CriticFlagKind, StepKind, StepStatus, Task, TaskStatus
from harness.storage import AuditRepository

STEP_STATUS = {
    TaskStatus.DONE: StepStatus.OK,
    TaskStatus.PARTIAL: StepStatus.PARTIAL,
    TaskStatus.CANCELLED: StepStatus.CANCELLED,
}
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
    _steps: dict[str, Step] = field(default_factory=dict, init=False)
    _budget: Budget = field(default_factory=Budget, init=False)
    _small_failed: bool = field(default=False, init=False)

    def begin(self, agent: str, goal: str) -> None:
        """Put a task on the board and start it, unless the agent already has one open."""
        if not self._open:
            # A run can go on for long, such as one that changes a draft again and again.
            self._budget.start()
        if agent not in self._open:
            task = self.board.add(self.run_id, agent, goal)
            self.board.start(task.id)
            self._open[agent] = task
            self._steps[agent] = begin(self.audit, self.run_id, StepKind.AGENT, agent)

    def end(self, agent: str, status: TaskStatus, error_type: str | None = None) -> None:
        self._steps.pop(agent).end(STEP_STATUS.get(status, StepStatus.ERROR), error_type)
        self.board.finish(self._open.pop(agent).id, status, error_type)

    def end_all(self, status: TaskStatus, error_type: str | None = None) -> None:
        for agent in list(self._open):
            self.end(agent, status, error_type)

    def flag(self, kind: CriticFlagKind, detail: str, email_id: str | None = None) -> None:
        """Record what the critic found. `detail` must be in our own words, without email text."""
        flag = CriticFlag(run_id=self.run_id, kind=kind, detail=detail, email_id=email_id)
        save_critic_flag(self.audit, flag)

    def cleaned(self, text: str) -> str:
        """An answer of a model as the user may see it."""
        clean = without_links(text)
        if clean != text:
            self.flag(CriticFlagKind.BLOCKED, LINKS_NOTE)
        return clean

    def _blocked(self, detail: str) -> None:
        self.flag(CriticFlagKind.BLOCKED, detail)

    def _model(self, settings: LlmSettings) -> LocalLlm:
        return LocalLlm(settings, self.audit, budget=self._budget)

    def agent(
        self,
        name: str,
        instruction: str,
        output: type[BaseModel],
        max_output_tokens: int,
        tools: list[Any] | None = None,
    ) -> LlmAgent:
        """`tools` must be in `harness.core.rights`."""
        require_rights(name, (tool.name for tool in tools or []))
        return LlmAgent(
            name=name,
            model=self._model(settings_for(name, self.settings)),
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
        if isinstance(root, Workflow):  # its agents are the steps, not the graph around them
            return await self._ask(root, message)
        if settings_for(root.name, self.settings) is not self.settings:
            if not self._small_failed:
                text = await self._ask_small(root, message)
                if text is not None:
                    return text
            root = root.clone(update={"model": self._model(self.settings)})
        with turn(self.audit, self.run_id, root.name):
            return await self._ask(root, message)

    async def _ask_small(self, agent: LlmAgent, message: str) -> str | None:
        """None if the main model has to do it: the small one is missing, failed, or gave no usable answer."""
        output = agent.output_schema
        try:
            with turn(self.audit, self.run_id, agent.name):
                text = await self._ask(agent, message)
            if isinstance(output, type) and issubclass(output, BaseModel):
                output.model_validate_json(text)
        except ValidationError:
            return None
        except ModelCallError as error:
            if error.error_type == RunLimitError.__name__:
                raise
            self._small_failed = True  # probably not installed: no more tries in this run
            return None
        return text

    async def _ask(self, root: LlmAgent | Workflow, message: str) -> str:
        output = root.output_schema if isinstance(root, LlmAgent) else None
        guard = GuardPlugin(self._blocked, output if isinstance(output, type) else None)
        plugins = [AuditPlugin(self.audit), guard]
        app = App(name="harness", root_agent=root, plugins=plugins)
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
        except LlmCallsLimitExceededError:
            # No answer is a bad answer: it gets another try, or fails with words that the user understands.
            self._blocked(f"The {root.name} agent took more than {MAX_MODEL_CALLS} steps.")
            return ""
        except ModelCallError as error:
            # A graph asks its agents through this function too: only the agent itself records it.
            if error.error_type == RunLimitError.__name__ and isinstance(root, LlmAgent):
                self._blocked("The work was stopped, because it took too many steps or too long.")
            raise
        finally:
            await runner.close()
        return _FENCE.sub("", text)
