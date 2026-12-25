"""Says what went wrong without technical words, for the simple mode."""

from __future__ import annotations

from harness.agents.news import NewsOutputError
from harness.agents.run import AgentOutputError
from harness.connectors.news import NewsError
from harness.core.errors import ToolError
from harness.llm import ModelCallError, RunLimitError

_SERVICES = {
    "Gmail": "Gmail",
    "Slack": "Slack",
    "GitHub": "GitHub",
    "Calendar": "Google Calendar",
}
"""By what the names of its errors start with."""
_WHAT_TO_DO = {
    "AnswerUnreadableError": "{} sent something that this app does not understand. Try again later.",
    "BusyError": "{} is busy. Try again in a few minutes.",
    "RefusedError": "{} does not let this app in. Open Profile and connect it again.",
    "SignInNeededError": "The sign-in to {} has ended. Open Profile and connect it again.",
    "UnreachableError": "{} cannot be reached. Check your internet connection.",
}


def explain_simply(error: Exception, technical: str) -> str:
    """`technical` is what the technical mode says. It is used for the errors of a sign-in, because those
    tell the user what to do."""
    name = error.error_type if isinstance(error, ToolError) else type(error).__name__
    for start, service in _SERVICES.items():
        if text := _WHAT_TO_DO.get(name.removeprefix(start)):
            return text.format(service)
    if isinstance(error, ModelCallError) and error.status_code == 404:
        return "The AI on this PC is not set up yet: its model is missing."
    if isinstance(error, ModelCallError) and error.error_type == RunLimitError.__name__:
        return "The AI took too long for this one, so it was stopped. Try again."
    if isinstance(error, ModelCallError):
        return (
            "The AI on this PC does not answer. Open Ollama from the Start menu, or restart the PC, and try"
            " again after a minute."
        )
    if isinstance(error, (AgentOutputError, NewsOutputError)):
        return "The AI did not manage this one. Try again."
    if isinstance(error, NewsError):
        return "The news cannot be read at the moment. Try again in a few minutes."
    if isinstance(error, ToolError) or technical.endswith(type(error).__name__):
        return "Something went wrong. Try again in a few minutes."
    return technical
