"""Settings that the user makes in the browser. They stay until the user changes them."""

from __future__ import annotations

from harness.storage.database import Database


class SettingsRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def get(self, name: str) -> str | None:
        with self._database.read() as connection:
            row = connection.execute(
                "SELECT value FROM settings WHERE name = ?", (name,)
            ).fetchone()
        return str(row["value"]) if row else None

    def set(self, name: str, value: str) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                "INSERT INTO settings (name, value) VALUES (?, ?)"
                " ON CONFLICT (name) DO UPDATE SET value = excluded.value",
                (name, value),
            )

    def delete(self, name: str) -> None:
        with self._database.transaction() as connection:
            connection.execute("DELETE FROM settings WHERE name = ?", (name,))

    def delete_all(self) -> None:
        with self._database.transaction() as connection:
            connection.execute("DELETE FROM settings")
