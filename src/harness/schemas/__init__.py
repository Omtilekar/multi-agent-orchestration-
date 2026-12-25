"""Pydantic message and result types shared across the harness."""

from __future__ import annotations

from harness.schemas.briefing import Briefing, BriefingDraft, CriticReport
from harness.schemas.chat import ChatAnswer, ChatContext, ChatReport, ChatTurn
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
    DayCount,
    FlagEntry,
    HistoryPage,
    HistoryTotals,
    RunStatus,
    RunSummary,
)
from harness.schemas.model_call import ModelCallRecord, ModelCallStatus
from harness.schemas.news import (
    Article,
    Headline,
    HeadlineList,
    NewsAnswer,
    NewsChoice,
    NewsReport,
    NewsSummary,
)
from harness.schemas.plan import Plan, PlanPart, PlanReport, PlanStep, Specialist, Topic
from harness.schemas.reply import (
    ChangeReport,
    OutlineReport,
    ReplyDraft,
    ReplyReport,
    ReplySentence,
)
from harness.schemas.task import MAX_GOAL_CHARS, Task, TaskStatus
from harness.schemas.tool_call import ToolCallRecord, ToolCallStatus

__all__ = [
    "MAX_GOAL_CHARS",
    "Article",
    "Briefing",
    "BriefingDraft",
    "CallEntry",
    "CallKind",
    "ChangeReport",
    "ChatAnswer",
    "ChatContext",
    "ChatReport",
    "ChatTurn",
    "Confidence",
    "CriticFlag",
    "CriticFlagKind",
    "CriticReport",
    "DayCount",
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
    "HistoryTotals",
    "ModelCallRecord",
    "ModelCallStatus",
    "NewsAnswer",
    "NewsChoice",
    "NewsReport",
    "NewsSummary",
    "OutlineReport",
    "Plan",
    "PlanPart",
    "PlanReport",
    "PlanStep",
    "ReplyDraft",
    "ReplyReport",
    "ReplySentence",
    "ReportItem",
    "RunStatus",
    "RunSummary",
    "SenderKind",
    "Specialist",
    "Task",
    "TaskStatus",
    "ToolCallRecord",
    "ToolCallStatus",
    "Topic",
]
