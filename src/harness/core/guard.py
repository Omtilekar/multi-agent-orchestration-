"""Stops an agent that asks for a tool it may not use, repeats itself, or goes on for too long.

`GuardPlugin` stands in front of every tool call of the model. `Budget` counts the model calls of one piece of work."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext
from pydantic import BaseModel

from harness.core.rights import rights_of
from harness.llm import RunLimitError

MAX_MODEL_CALLS = 6
"""For each try of an agent to answer. The last one can only be the answer."""
MAX_TOOL_CALLS = 4
"""For each try of an agent to answer. Two searches are normal."""
MAX_WORK_CALLS = 60
"""Model calls for one piece of work, such as the answer of one agent with its critic. A briefing with all its
retries needs about 30."""
MAX_WORK_S = 30 * 60
"""Of the model at work, without the wait for its turn. Long, because a PC without a graphics card is slow."""

_ANSWER_NOW = "You have no tools any more. Write your final answer now, as JSON."

type Report = Callable[[str], None]
"""Gets what was stopped, in our own words."""


class GuardPlugin(BasePlugin):
    """Make a new one for each question to an agent, and list it after `AuditPlugin`, so that what it refuses is
    recorded. The model gets the refusal as the result of the tool. From then on it has no tools and can only answer in the
    shape of `output`, because a small model repeats a refused call until its limit, and the user gets no answer."""

    def __init__(self, report: Report, output: type[BaseModel] | None = None) -> None:
        super().__init__(name="guard")
        self._report = report
        self._output = output
        self._model_calls = 0
        self._refused = False
        self._calls: dict[str, list[str]] = {}

    async def before_model_callback(
        self, *, callback_context: CallbackContext, llm_request: LlmRequest
    ) -> LlmResponse | None:
        self._model_calls += 1
        last = self._refused or self._model_calls >= MAX_MODEL_CALLS
        if last and self._output and llm_request.config.tools:
            llm_request.config.tools = None
            llm_request.tools_dict.clear()
            llm_request.set_output_schema(self._output)
            llm_request.append_instructions([_ANSWER_NOW])
        return None

    async def before_tool_callback(
        self, *, tool: BaseTool, tool_args: dict[str, Any], tool_context: ToolContext
    ) -> dict[str, str] | None:
        # ADK's own tool for the final answer, or its stand-in for a tool that does not exist.
        if tool.name == "set_model_response" or type(tool) is BaseTool:
            return None
        agent = tool_context.agent_name
        if not isinstance(tool, FunctionTool) or tool.name not in rights_of(agent).tools:
            return self._refuse(
                f"The {agent} agent asked for a tool that it may not use.",
                "You may not use this tool. Give your final answer.",
            )
        calls = self._calls.setdefault(agent, [])
        if len(calls) >= MAX_TOOL_CALLS:
            return self._refuse(
                f"The {agent} agent used its tool more than {MAX_TOOL_CALLS} times.",
                "No more calls. Give your final answer from what you have.",
            )
        call = json.dumps([tool.name, tool_args], sort_keys=True, default=str)
        if call in calls:
            return self._refuse(
                f"The {agent} agent made the same call twice.",
                "You already made this call: use its result, and answer now.",
            )
        calls.append(call)
        return None

    def _refuse(self, reported: str, told: str) -> dict[str, str]:
        self._refused = True
        self._report(reported)
        return {"error": told}


class Budget:
    """Starts again with each piece of work."""

    def __init__(self, max_calls: int = MAX_WORK_CALLS, max_seconds: float = MAX_WORK_S) -> None:
        self._max_calls, self._max_seconds = max_calls, max_seconds
        self.start()

    def start(self) -> None:
        self._calls, self._seconds = 0, 0.0

    def take(self) -> None:
        """Before each model call."""
        if self._calls >= self._max_calls or self._seconds >= self._max_seconds:
            raise RunLimitError
        self._calls += 1

    def spent(self, seconds: float) -> None:
        self._seconds += seconds
