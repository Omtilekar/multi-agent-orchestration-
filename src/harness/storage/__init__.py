"""Repository layer: the only place that talks to SQLite."""

from __future__ import annotations

from harness.storage.audit import AuditRepository
from harness.storage.briefings import BriefingRepository
from harness.storage.chats import ChatRepository
from harness.storage.database import DEMO_FILE, Database, database_path
from harness.storage.feedback import FeedbackRepository
from harness.storage.history import HistoryRepository, Search
from harness.storage.notes import NoteRepository
from harness.storage.outside import OutsideRepository
from harness.storage.search import SearchRepository
from harness.storage.settings import SettingsRepository
from harness.storage.tasks import TaskRepository

__all__ = [
    "DEMO_FILE",
    "AuditRepository",
    "BriefingRepository",
    "ChatRepository",
    "Database",
    "FeedbackRepository",
    "HistoryRepository",
    "NoteRepository",
    "OutsideRepository",
    "Search",
    "SearchRepository",
    "SettingsRepository",
    "TaskRepository",
    "database_path",
]
