"""What the user thought of summaries, reply drafts and the importance of mail."""

from __future__ import annotations

from datetime import datetime

from harness.schemas import Feedback
from harness.storage.database import Database

MAX_ENTRIES = 1000


class FeedbackRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def add(self, entry: Feedback) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO feedback (verdict, email_id, sender, subject, ai_text, user_text, model, created_at)
                VALUES (:verdict, :email_id, :sender, :subject, :ai_text, :user_text, :model, :created_at)
                """,
                entry.model_dump(mode="json"),
            )
            connection.execute(
                "DELETE FROM feedback WHERE id NOT IN (SELECT id FROM feedback ORDER BY id DESC LIMIT ?)",
                (MAX_ENTRIES,),
            )

    def all(self) -> list[Feedback]:
        """Oldest first."""
        with self._database.read() as connection:
            rows = connection.execute(
                "SELECT verdict, email_id, sender, subject, ai_text, user_text, model, created_at"
                " FROM feedback ORDER BY id"
            ).fetchall()
        return [Feedback.model_validate(dict(row)) for row in rows]

    def delete_all(self) -> int:
        with self._database.transaction() as connection:
            return connection.execute("DELETE FROM feedback").rowcount

    def delete_before(self, cutoff: datetime) -> int:
        with self._database.transaction() as connection:
            return connection.execute(
                "DELETE FROM feedback WHERE datetime(created_at) < datetime(?)",
                (cutoff.isoformat(),),
            ).rowcount
