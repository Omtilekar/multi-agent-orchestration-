"""Writes every tool call to the audit log. Add `AuditPlugin` to each ADK runner, first in the list."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from typing import Any
from weakref import WeakKeyDictionary

from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext
from pydantic_core import to_jsonable_python

from harness.core.errors import ToolError
from harness.llm import current_run_id
from harness.schemas import ToolCallRecord, ToolCallStatus
from harness.storage import AuditRepository

logger = logging.getLogger(__name__)

# The model writes the arguments, so without a limit it could copy a long email into the log.
MAX_ARGS_CHARS = 500

# Stored instead of the arguments of anything but our own tools. ADK's `set_model_response` carries the
# agent's answer, and a tool the model made up can carry anything: both may quote emails.
_OMITTED = {"omitted": "not one of our tools"}
UNKNOWN_TOOL = "<unknown tool>"
"""Stored instead of a tool name the model made up."""


class AuditPlugin(BasePlugin):
    """Sees the tool calls of every agent in the runner, so no agent has to opt in.

    ADK stops at the first plugin that returns a value, so one listed earlier could hide a call.
    The callbacks here return None, which leaves the call as it is.
    """

    def __init__(self, audit: AuditRepository) -> None:
        super().__init__(name="audit")
        self._audit = audit
        # ADK passes the same context object to the callbacks of one call.
        self._started: WeakKeyDictionary[ToolContext, float] = WeakKeyDictionary()

    async def before_tool_callback(
        self, *, tool: BaseTool, tool_args: dict[str, Any], tool_context: ToolContext
    ) -> None:
        self._started[tool_context] = time.perf_counter()

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: Any,
    ) -> None:
        # ADK and many tools report a failure as {"error": message} instead of raising.
        failed = isinstance(result, dict) and bool(result.get("error"))
        self._record(
            tool,
            tool_args,
            tool_context,
            ToolCallStatus.ERROR if failed else ToolCallStatus.OK,
            result_sha256=_sha256(result),
            error_type="ErrorResult" if failed else None,
        )

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: BaseException,  # ADK also reports a cancelled call here
    ) -> None:
        cancelled = isinstance(error, asyncio.CancelledError)
        status = ToolCallStatus.CANCELLED if cancelled else ToolCallStatus.ERROR
        error_type = error.error_type if isinstance(error, ToolError) else type(error).__name__
        self._record(tool, tool_args, tool_context, status, error_type=error_type)

    def _record(
        self,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        status: ToolCallStatus,
        *,
        result_sha256: str | None = None,
        error_type: str | None = None,
    ) -> None:
        """A broken audit log must not lose a good answer or hide the real error."""
        started_at = self._started.pop(tool_context, None)
        if started_at is None:  # already recorded as an error that another callback then handled
            return
        # ADK stands in a plain BaseTool for a tool that does not exist.
        name = UNKNOWN_TOOL if type(tool) is BaseTool else tool.name
        args = tool_args if isinstance(tool, FunctionTool) else _OMITTED
        try:
            self._audit.record_tool_call(
                ToolCallRecord(
                    run_id=current_run_id(),
                    agent=tool_context.agent_name,
                    tool=name,
                    status=status,
                    duration_s=time.perf_counter() - started_at,
                    args=_to_json(args)[:MAX_ARGS_CHARS],
                    result_sha256=result_sha256,
                    error_type=error_type,
                )
            )
        except Exception as failure:
            logger.error(
                "tool_call record failed: %s (run %s)", type(failure).__name__, current_run_id()
            )


def _to_json(value: Any) -> str:
    """Equal JSON-like values give equal text, whatever order their keys are in."""
    plain = to_jsonable_python(value, bytes_mode="base64", fallback=str)
    return json.dumps(plain, sort_keys=True)


def _sha256(value: Any) -> str | None:
    try:
        return hashlib.sha256(_to_json(value).encode()).hexdigest()
    except Exception as failure:  # the call is still worth recording
        logger.warning("tool result could not be hashed: %s", type(failure).__name__)
        return None
