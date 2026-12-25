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
from harness.schemas.history import (
    CallEntry,
    CallKind,
    CriticFlag,
    CriticFlagKind,
    FlagEntry,
    HistoryPage,
    RunStatus,
    RunSummary,
)
from harness.schemas.model_call import ModelCallRecord, ModelCallStatus
from harness.schemas.news import Article, Headline, HeadlineList, NewsReport, NewsSummary
from harness.schemas.task import MAX_GOAL_CHARS, Task, TaskStatus
from harness.schemas.tool_call import ToolCallRecord, ToolCallStatus

__all__ = [
    "MAX_GOAL_CHARS",
    "Article",
    "Briefing",
    "BriefingDraft",
    "CallEntry",
    "CallKind",
    "Confidence",
    "CriticFlag",
    "CriticFlagKind",
    "CriticReport",
    "Email",
    "EmailCategory",
    "EmailItem",
    "EmailReport",
    "EmailResult",
    "EmailSearchResult",
    "EmailSource",
    "EmailView",
    "FlagEntry",
    "FoundEmails",
    "Headline",
    "HeadlineList",
    "HistoryPage",
    "ModelCallRecord",
    "ModelCallStatus",
    "NewsReport",
    "NewsSummary",
    "ReportItem",
    "RunStatus",
    "RunSummary",
    "SenderKind",
    "Task",
    "TaskStatus",
    "ToolCallRecord",
    "ToolCallStatus",
]
