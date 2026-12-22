"""How agents call our tools."""

from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable
from typing import Any, get_type_hints

from google.adk.tools.function_tool import FunctionTool
from google.adk.tools.tool_context import ToolContext
from pydantic import BaseModel, ConfigDict, ValidationError, create_model

from harness.core.errors import ToolError


class ModelTool(FunctionTool):
    """Wraps a function, async or not, that returns a Pydantic model.

    ADK passes on arguments as the model wrote them, so `"7"` or `null` would crash a tool that wants a
    number. It would also show the model the result's `repr` instead of its JSON, and log the message of
    any exception, which can quote an email.
    """

    def __init__(self, func: Callable[..., BaseModel | Awaitable[BaseModel]]) -> None:
        super().__init__(func)
        hints = get_type_hints(func)
        fields: dict[str, Any] = {
            name: (hints[name], ... if parameter.default is parameter.empty else parameter.default)
            for name, parameter in inspect.signature(func).parameters.items()
        }
        self._args = create_model("Args", __config__=ConfigDict(extra="ignore"), **fields)

    async def run_async(self, *, args: dict[str, Any], tool_context: ToolContext) -> Any:
        given = {name: value for name, value in args.items() if value is not None}
        try:
            checked = dict(self._args.model_validate(given))
        except ValidationError as error:
            wrong = ", ".join(sorted({str(detail["loc"][0]) for detail in error.errors()}))
            return {"error": f"Missing or wrong type: {wrong}. Correct it and call the tool again."}
        try:
            result = await super().run_async(args=checked, tool_context=tool_context)
            return result.model_dump(mode="json") if isinstance(result, BaseModel) else result
        except Exception as error:
            failure = ToolError(self.name, error)
        raise failure  # out here, so the original is not attached as its context
