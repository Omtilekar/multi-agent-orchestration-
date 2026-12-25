"""Pydantic message and result types shared across the harness."""

from __future__ import annotations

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
)
from harness.schemas.model_call import ModelCallRecord, ModelCallStatus
from harness.schemas.news import Article, Headline, HeadlineList, NewsReport, NewsSummary
from harness.schemas.task import MAX_GOAL_CHARS, Task, TaskStatus
from harness.schemas.tool_call import ToolCallRecord, ToolCallStatus

__all__ = [
    "MAX_GOAL_CHARS",
    "Article",
    "Confidence",
    "Email",
    "EmailCategory",
    "EmailItem",
    "EmailReport",
    "EmailResult",
    "EmailSearchResult",
    "EmailSource",
    "EmailView",
    "FoundEmails",
    "Headline",
    "HeadlineList",
    "ModelCallRecord",
    "ModelCallStatus",
    "NewsReport",
    "NewsSummary",
    "ReportItem",
    "Task",
    "TaskStatus",
    "ToolCallRecord",
    "ToolCallStatus",
]
