"""Audit log rows: one per model call, tool call, critic flag and step of a trace. Rows never change, and go once old."""

from __future__ import annotations

from datetime import datetime

from harness.schemas import CriticFlag, ModelCallRecord, SpanRecord, ToolCallRecord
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

    def record_critic_flag(self, flag: CriticFlag) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO critic_flags (run_id, kind, detail, email_id, created_at)
                VALUES (:run_id, :kind, :detail, :email_id, :created_at)
                """,
                flag.model_dump(mode="json"),
            )

    def record_span(self, span: SpanRecord) -> None:
        with self._database.transaction() as connection:
            connection.execute(
                """
                INSERT INTO spans (run_id, span_id, parent_id, kind, name, agent, status, error_type,
                    waited_s, prompt_tokens, output_tokens, started_at, ended_at)
                VALUES (:run_id, :span_id, :parent_id, :kind, :name, :agent, :status, :error_type,
                    :waited_s, :prompt_tokens, :output_tokens, :started_at, :ended_at)
                """,
                span.model_dump(mode="json"),
            )

    def delete_before(self, cutoff: datetime) -> int:
        """Delete the calls, critic flags and steps from before `cutoff`. Returns how many."""
        # datetime() turns both sides into UTC, whatever offset they were written with.
        statements = (
            "DELETE FROM model_calls WHERE datetime(finished_at) < datetime(?)",
            "DELETE FROM tool_calls WHERE datetime(finished_at) < datetime(?)",
            "DELETE FROM critic_flags WHERE datetime(created_at) < datetime(?)",
            "DELETE FROM spans WHERE datetime(ended_at) < datetime(?)",
        )
        with self._database.transaction() as connection:
            return sum(
                connection.execute(statement, (cutoff.isoformat(),)).rowcount
                for statement in statements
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
