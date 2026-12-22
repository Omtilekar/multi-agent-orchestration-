"""Audit log rows: one per model call and one per tool call. Rows are only ever added."""

from __future__ import annotations

from harness.schemas import ModelCallRecord, ToolCallRecord
from harness.storage.database import Database


class AuditRepository:
    def __init__(self, database: Database) -> None:
        self._database = database

    def record(self, call: ModelCallRecord) -> None:
        """Named to fit `harness.llm.ModelCallRecorder`, so `LocalLlm` can write here directly."""
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO model_calls (run_id, model, status, queue_wait_s, duration_s,
                    prompt_tokens, output_tokens, error_type, finished_at)
                VALUES (:run_id, :model, :status, :queue_wait_s, :duration_s,
                    :prompt_tokens, :output_tokens, :error_type, :finished_at)
                """,
                call.model_dump(mode="json"),
            )

    def record_tool_call(self, call: ToolCallRecord) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO tool_calls (run_id, agent, tool, status, duration_s,
                    args, result_sha256, error_type, finished_at)
                VALUES (:run_id, :agent, :tool, :status, :duration_s,
                    :args, :result_sha256, :error_type, :finished_at)
                """,
                call.model_dump(mode="json"),
            )

    def model_calls(self, run_id: str) -> list[ModelCallRecord]:
        """The run's model calls, in the order they finished."""
        with self._database.transaction() as connection:
            rows = connection.execute(
                """
                SELECT run_id, model, status, queue_wait_s, duration_s,
                    prompt_tokens, output_tokens, error_type, finished_at
                FROM model_calls WHERE run_id = ? ORDER BY id
                """,
                (run_id,),
            ).fetchall()
        return [ModelCallRecord.model_validate(dict(row)) for row in rows]

    def tool_calls(self, run_id: str) -> list[ToolCallRecord]:
        """The run's tool calls, in the order they finished."""
        with self._database.transaction() as connection:
            rows = connection.execute(
                """
                SELECT run_id, agent, tool, status, duration_s,
                    args, result_sha256, error_type, finished_at
                FROM tool_calls WHERE run_id = ? ORDER BY id
                """,
                (run_id,),
            ).fetchall()
        return [ToolCallRecord.model_validate(dict(row)) for row in rows]
