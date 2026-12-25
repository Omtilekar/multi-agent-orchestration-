"""Made-up runs for the tests of the history and the dashboard."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from harness.schemas import (
    Briefing,
    Confidence,
    CriticFlag,
    CriticFlagKind,
    EmailResult,
    EmailSource,
    ModelCallRecord,
    ModelCallStatus,
    Task,
    TaskStatus,
    ToolCallRecord,
    ToolCallStatus,
)
from harness.storage import AuditRepository, BriefingRepository, Database, TaskRepository


class MadeUpHistory:
    def __init__(self, path: Path) -> None:
        self.database = Database(path)
        self.audit = AuditRepository(self.database)
        self._tasks = TaskRepository(self.database)

    def task(
        self,
        run_id: str,
        at: datetime,
        goal: str = "What is new?",
        status: TaskStatus = TaskStatus.DONE,
        agent: str = "email",
        error_type: str | None = None,
        seconds: float = 12,
    ) -> None:
        ended = status not in (TaskStatus.QUEUED, TaskStatus.RUNNING)
        self._tasks.add(
            Task(
                run_id=run_id,
                agent=agent,
                goal=goal,
                status=status,
                error_type=error_type,
                created_at=at,
                started_at=at,
                finished_at=at + timedelta(seconds=seconds) if ended else None,
            )
        )

    def tool(
        self,
        run_id: str | None,
        at: datetime,
        args: str = '{"days": 2}',
        status: ToolCallStatus = ToolCallStatus.OK,
        tool: str = "search_emails",
        agent: str = "email",
        error_type: str | None = None,
    ) -> None:
        self.audit.record_tool_call(
            ToolCallRecord(
                run_id=run_id,
                agent=agent,
                tool=tool,
                status=status,
                duration_s=0.4,
                args=args,
                error_type=error_type,
                finished_at=at,
            )
        )

    def model(self, run_id: str, at: datetime) -> None:
        self.audit.record(
            ModelCallRecord(
                run_id=run_id,
                model="ollama_chat/bonsai-2:9b",
                status=ModelCallStatus.OK,
                queue_wait_s=0,
                duration_s=3.2,
                prompt_tokens=2814,
                output_tokens=196,
                finished_at=at,
            )
        )

    def flag(
        self,
        run_id: str,
        at: datetime,
        kind: CriticFlagKind = CriticFlagKind.WITHHELD,
        detail: str = "Contains text that gives orders to an AI, so its text was not read.",
        email_id: str | None = "mail-1",
    ) -> None:
        self.audit.record_critic_flag(
            CriticFlag(run_id=run_id, kind=kind, detail=detail, email_id=email_id, created_at=at)
        )

    def briefing(self, run_id: str, at: datetime, sender: str, subject: str) -> None:
        source = EmailSource(email_id="mail-1", sender=sender, subject=subject, received_at=at)
        result = EmailResult(
            answer="a", items=[], sources=[source], confidence=Confidence.HIGH, left_out=0
        )
        BriefingRepository(self.database).save(
            Briefing(
                day=at.date(), created_at=at, run_id=run_id, days=2, overview=None, email=result
            )
        )
