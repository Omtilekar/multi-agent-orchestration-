"""How agents call our tools."""

from __future__ import annotations

from typing import Any

from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext
from pydantic import BaseModel


class ModelTool(FunctionTool):
    """For tools that return a Pydantic model. ADK would send the model its `repr`, not its JSON."""

    async def run_async(self, *, args: dict[str, Any], tool_context: ToolContext) -> Any:
        result = await super().run_async(args=args, tool_context=tool_context)
        return result.model_dump(mode="json") if isinstance(result, BaseModel) else result
