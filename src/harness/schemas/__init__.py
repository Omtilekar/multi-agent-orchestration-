"""Pydantic message and result types shared across the harness."""

from __future__ import annotations

from harness.schemas.briefing import Briefing, BriefingDraft, CriticReport
from harness.schemas.email import (
    Confidence,
    Email,
    EmailCategory,
    EmailItem,
    EmailReport,
    EmailResult,
    EmailSearchResult,
    EmailSource,
    EmailView,
    FoundEmails,
    ReportItem,
    SenderKind,
)
from harness.schemas.model_call import ModelCallRecord, ModelCallStatus
from harness.schemas.task import MAX_GOAL_CHARS, Task, TaskStatus
from harness.schemas.tool_call import ToolCallRecord, ToolCallStatus

__all__ = [
    "MAX_GOAL_CHARS",
    "Briefing",
    "BriefingDraft",
    "Confidence",
    "CriticReport",
    "Email",
    "EmailCategory",
    "EmailItem",
    "EmailReport",
    "EmailResult",
    "EmailSearchResult",
    "EmailSource",
    "EmailView",
    "FoundEmails",
    "ModelCallRecord",
    "ModelCallStatus",
    "ReportItem",
    "SenderKind",
    "Task",
    "TaskStatus",
    "ToolCallRecord",
    "ToolCallStatus",
]
