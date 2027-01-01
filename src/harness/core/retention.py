"""Deletes old rows from the database. Each entry point runs this once at startup."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta

from harness.storage import (
    AuditRepository,
    BriefingRepository,
    ChatRepository,
    Database,
    FeedbackRepository,
    NoteRepository,
    OutsideRepository,
    SearchRepository,
    TaskRepository,
)

logger = logging.getLogger(__name__)

DEFAULT_DAYS = 30
MAX_DAYS = 3650
SEARCH_DAYS = 365
"""The longest time that the user can choose for the search index. Its updates keep to what was chosen."""
FEEDBACK_DAYS = 180
"""Longer than the records, because the AI would forget what it has learned."""


def retention_days(env: Mapping[str, str] | None = None) -> int:
    """How long to keep records, from HARNESS_RETENTION_DAYS. An empty value counts as unset."""
    source = os.environ if env is None else env
    text = source.get("HARNESS_RETENTION_DAYS") or str(DEFAULT_DAYS)
    if not re.fullmatch(r"[0-9]{1,4}", text) or not 1 <= int(text) <= MAX_DAYS:
        raise ValueError(f"HARNESS_RETENTION_DAYS must be a whole number from 1 to {MAX_DAYS}")
    return int(text)


def delete_old_records(database: Database, days: int) -> int:
    """Delete all records older than `days`, and feedback older than half a year. Notes stay until the day that the user
    chose. Below 0, everything goes, also the notes.
    Returns how many rows went."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    deleted = AuditRepository(database).delete_before(cutoff)
    deleted += TaskRepository(database).delete_before(cutoff)
    deleted += BriefingRepository(database).delete_before(cutoff)
    deleted += ChatRepository(database).delete_before(cutoff)
    deleted += OutsideRepository(database).delete_before(cutoff)
    feedback = cutoff if days < 0 else datetime.now(UTC) - timedelta(days=FEEDBACK_DAYS)
    deleted += FeedbackRepository(database).delete_before(feedback)
    index = SearchRepository(database)
    old = datetime.now(UTC) - timedelta(days=SEARCH_DAYS)
    deleted += index.delete_all() if days < 0 else index.delete_before(old)
    notes = NoteRepository(database)
    deleted += notes.delete_all() if days < 0 else notes.delete_expired(datetime.now(UTC))
    database.compact()  # always, in case an earlier start stopped before it got here
    logger.info("deleted %d records older than %d days", deleted, days)
    return deleted
