"""Saved briefings: one per day, so a second run on the same day replaces the first."""

from __future__ import annotations

from datetime import date, datetime

from harness.schemas import Briefing
from harness.storage.database import Database


class BriefingRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def save(self, briefing: Briefing) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO briefings (day, created_at, content) VALUES (?, ?, ?)
                ON CONFLICT (day) DO UPDATE
                SET created_at = excluded.created_at, content = excluded.content
                """,
                (
                    briefing.day.isoformat(),
                    briefing.created_at.isoformat(),
                    briefing.model_dump_json(),
                ),
            )

    def get(self, day: date) -> Briefing | None:
        with self._database.transaction() as connection:
            row = connection.execute(
                "SELECT content FROM briefings WHERE day = ?", (day.isoformat(),)
            ).fetchone()
        return Briefing.model_validate_json(row["content"]) if row else None

    def last_day_before(self, day: date) -> date | None:
        with self._database.transaction() as connection:
            row = connection.execute(
                "SELECT max(day) AS day FROM briefings WHERE day < ?", (day.isoformat(),)
            ).fetchone()
        return date.fromisoformat(row["day"]) if row["day"] else None

    def delete_before(self, cutoff: datetime) -> int:
        """Delete the briefings made before `cutoff`. Returns how many."""
        with self._database.transaction() as connection:
            return connection.execute(
                "DELETE FROM briefings WHERE datetime(created_at) < datetime(?)",
                (cutoff.isoformat(),),
            ).rowcount
