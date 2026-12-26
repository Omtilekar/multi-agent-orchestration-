"""What each agent may do. The only place that says so: an agent that is not listed gets no tool at all.

Every tool here only reads. A tool that sends, changes or deletes something must never be added:
only the user does that, through `core/approval.py` or a form (ADR 0019 and 0029)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Rights:
    tools: frozenset[str] = frozenset()
    """Of our own, that the model may call."""
    reads: str = "Only the question"
    """What the agent gets to see, for the technical mode."""


NO_RIGHTS = Rights()
RIGHTS = {
    "email": Rights(
        frozenset({"search_emails"}),
        "Mail. When it sorts, also your notes about you and the senders",
    ),
    "slack": Rights(frozenset({"search_slack"}), "Slack messages"),
    "critic": Rights(reads="The mail and messages that another agent has read"),
    "alike": Rights(reads="Subjects of mails that you marked, and new mails of the same senders"),
    "relevance": Rights(reads="Your notes for the memory, and new mails that seem important"),
    "summary": Rights(reads="The one mail that you open, and your notes about its sender"),
    "reply": Rights(
        reads="The one mail that you answer, what you type, and your notes about replies and the sender"
    ),
    "search": Rights(
        reads="Your question, and the parts of your mail, Slack messages and notes that fit it best"
    ),
    "memory": Rights(reads="The one mail that you want a note from"),
    "meetings": Rights(reads="One mail at a time"),
    "news": Rights(reads="Public news, and your question about it"),
    "planner": Rights(reads="Only your question"),
    "chat": Rights(reads="Your question, earlier chats and your notes"),
    "synthesizer": Rights(reads="The summaries of important mail"),
}


class NotAllowedError(Exception):
    """An agent was given a tool that it may not have. A mistake in our code, never in a mail."""


def rights_of(agent: str) -> Rights:
    return RIGHTS.get(agent, NO_RIGHTS)


def require_rights(agent: str, tools: Iterable[str]) -> None:
    if extra := set(tools) - rights_of(agent).tools:
        raise NotAllowedError(f"the {agent} agent may not use {', '.join(sorted(extra))}")
