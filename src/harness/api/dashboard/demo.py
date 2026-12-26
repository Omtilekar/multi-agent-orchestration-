"""Made-up runs, to show the dashboard to other people. No model is called and no real data is read."""

from __future__ import annotations

import json
import random
import time
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock, Thread
from uuid import uuid4

from harness.core.retention import delete_old_records
from harness.schemas import (
    Briefing,
    Confidence,
    CriticFlag,
    CriticFlagKind,
    EmailResult,
    EmailSource,
    ModelCallRecord,
    ModelCallStatus,
    SpanRecord,
    StepKind,
    StepStatus,
    Task,
    TaskStatus,
    ToolCallRecord,
    ToolCallStatus,
)
from harness.storage import (
    DEMO_FILE,
    AuditRepository,
    BriefingRepository,
    Database,
    SettingsRepository,
    TaskRepository,
)

MODEL = "ollama_chat/bonsai-2:9b"
_HOSTILE = EmailSource(
    email_id="fake-injection",
    sender="Kai Lund <kai@partner.example>",
    subject="Pilot report",
    received_at=datetime(2026, 1, 1, tzinfo=UTC),
)


@dataclass(frozen=True)
class Begin:
    agent: str
    goal: str | None = None
    """None: the question of the run."""


@dataclass(frozen=True)
class End:
    agent: str
    status: TaskStatus = TaskStatus.DONE
    error_type: str | None = None


@dataclass(frozen=True)
class Model:
    seconds: float
    tokens_in: int
    tokens_out: int
    agent: str | None = None
    """None: the one that began last and is still at work."""


@dataclass(frozen=True)
class Tool:
    agent: str
    name: str
    seconds: float
    args: tuple[tuple[str, object], ...] = ()
    error_type: str | None = None


@dataclass(frozen=True)
class Flag:
    kind: CriticFlagKind
    detail: str


type Step = Begin | End | Model | Tool | Flag


@dataclass(frozen=True)
class Script:
    question: str
    steps: Sequence[Step]
    briefing: bool = False


_WITHHELD = Flag(
    CriticFlagKind.WITHHELD,
    "Contains text that gives orders to an AI, so its text was not read.",
)
_PLAN = (Begin("planner"), Model(0.8, 412, 38), End("planner"))
_CHECK = (Begin("critic", "Check the email agent's answer"), Model(1.3, 2140, 9), End("critic"))


def _search(*words: str, days: int = 7) -> Tool:
    return Tool("email", "search_emails", 0.4, (("words", list(words)), ("days", days)))


def _email(*words: str) -> tuple[Step, ...]:
    return (
        Begin("email"),
        Model(1.2, 903, 31),
        _search(*words),
        Model(3.1, 2870, 164),
        *_CHECK,
        End("email"),
    )


_NEWS = (
    Begin("news"),
    Tool("news", "list_headlines", 0.9),
    Model(1.0, 1320, 22),
    Tool("news", "read_article", 0.6, (("id", "techcrunch-1"),)),
    Model(2.4, 1985, 143),
    End("news"),
)
# The one that the button plays: every kind of step, in about 15 seconds.
SHOWCASE = Script(
    "What does the school want, and what did Quillmind release?",
    (
        *_PLAN,
        Begin("email", "What does the school want?"),
        Model(1.2, 903, 31),
        _search("school"),
        Model(2.8, 2870, 171),
        Begin("critic", "Check the email agent's answer"),
        _WITHHELD,
        Flag(CriticFlagKind.MISTAKE, "Draft 1: email 2 is advertising, so it cannot be urgent"),
        Model(2.2, 2934, 158, agent="email"),
        Model(1.3, 2140, 9),
        End("critic"),
        End("email"),
        Begin("news", "What did Quillmind release?"),
        *_NEWS[1:],
    ),
)
_SCRIPTS = (
    Script(
        "Give an overview of the new email",
        (
            Begin("email"),
            _search(days=2),
            Model(3.4, 3105, 212),
            Begin("critic", "Check the email agent's answer"),
            _WITHHELD,
            Model(1.3, 2140, 9),
            End("critic"),
            End("email"),
            Begin("synthesizer", "Write the briefing"),
            Model(0.9, 540, 35),
            End("synthesizer"),
        ),
        briefing=True,
    ),
    Script("What needs my attention?", _email()),
    Script("Did the school write about Friday?", (*_PLAN, *_email("school"))),
    Script("Is there anything new about small open models?", (*_PLAN, *_NEWS)),
    Script("When is the vendor contract due?", (*_PLAN, *_email("contract"))),
    Script(
        "And who else has to sign it?",
        (*_PLAN, Begin("chat"), Model(1.1, 1204, 44), End("chat")),
    ),
    Script(
        "Is the budget sheet ready, and any AI news today?", (*_PLAN, *_email("budget"), *_NEWS)
    ),
    SHOWCASE,
    Script(
        "Has Tom sent the invitation?",
        (
            *_PLAN,
            Begin("email"),
            Model(1.2, 903, 31),
            Tool("email", "search_emails", 5.2, (("words", ["Tom"]),), "GmailBusyError"),
            End("email", TaskStatus.FAILED, "ToolError"),
        ),
    ),
    Script(
        "What did I miss last week?",
        (
            *_PLAN,
            Begin("email"),
            Model(1.2, 903, 31),
            _search(),
            Model(4.6, 5904, 288),
            *_CHECK,
            End("email", TaskStatus.PARTIAL),
        ),
    ),
)


class _Past:
    """A clock that only counts."""

    def __init__(self, start: datetime) -> None:
        self._now = start

    def now(self) -> datetime:
        return self._now

    def wait(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)


class _Live:
    def now(self) -> datetime:
        return datetime.now(UTC)

    def wait(self, seconds: float) -> None:
        time.sleep(seconds)


class _Trace:
    """Records the steps of a made-up run as `harness.core.tracing` does for a real one."""

    def __init__(self, audit: AuditRepository, run_id: str) -> None:
        self._audit, self._run_id = audit, run_id
        self._agents: dict[str, tuple[str, datetime, str | None]] = {}
        self._turns: dict[str, int] = {}
        self._turn: tuple[str, str, datetime] | None = None

    def begin(self, agent: str, now: datetime) -> None:
        self._end_turn(now)
        above = list(self._agents.values())
        self._agents[agent] = _span_id(), now, above[-1][0] if above else None
        self._turns[agent] = 0

    def end(self, step: End, now: datetime) -> None:
        self._end_turn(now)
        span_id, start, above = self._agents.pop(step.agent)
        status = {TaskStatus.DONE: StepStatus.OK, TaskStatus.PARTIAL: StepStatus.PARTIAL}
        self._save(
            StepKind.AGENT,
            step.agent,
            step.agent,
            start,
            now,
            above,
            span_id=span_id,
            status=status.get(step.status, StepStatus.ERROR),
            error_type=step.error_type,
        )

    def call(self, step: Model | Tool, start: datetime, now: datetime) -> None:
        agent = step.agent or list(self._agents)[-1]
        if self._turn and self._turn[0] != agent:
            self._end_turn(start)
        # Code calls the tools of the news agent before it asks the model.
        if not self._turn and isinstance(step, Model):
            self._turn = agent, _span_id(), start
            self._turns[agent] += 1
        above = self._turn[1] if self._turn else self._agents[agent][0]
        if isinstance(step, Tool):
            status = StepStatus.ERROR if step.error_type else StepStatus.OK
            error = step.error_type
            self._save(
                StepKind.TOOL, step.name, agent, start, now, above, status=status, error_type=error
            )
            return
        self._save(
            StepKind.MODEL,
            MODEL.removeprefix("ollama_chat/"),
            agent,
            start,
            now,
            above,
            prompt_tokens=step.tokens_in,
            output_tokens=step.tokens_out,
        )

    def _end_turn(self, now: datetime) -> None:
        if self._turn:
            agent, span_id, start = self._turn
            self._turn = None
            number, above = str(self._turns[agent]), self._agents[agent][0]
            self._save(StepKind.TURN, number, agent, start, now, above, span_id=span_id)

    def _save(
        self,
        kind: StepKind,
        name: str,
        agent: str,
        start: datetime,
        end: datetime,
        above: str | None,
        *,
        span_id: str | None = None,
        status: StepStatus = StepStatus.OK,
        error_type: str | None = None,
        prompt_tokens: int | None = None,
        output_tokens: int | None = None,
    ) -> None:
        self._audit.record_span(
            SpanRecord(
                run_id=self._run_id,
                span_id=span_id or _span_id(),
                parent_id=above,
                kind=kind,
                name=name,
                agent=agent,
                status=status,
                error_type=error_type,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
                started_at=start,
                ended_at=end,
            )
        )


class Demo:
    def __init__(self, database: Database) -> None:
        if database.path.name != DEMO_FILE:  # `fill` deletes everything in it
            raise ValueError(f"made-up runs belong in {DEMO_FILE}")
        self._database = database
        self._tasks = TaskRepository(database)
        self._audit = AuditRepository(database)
        self._lock = Lock()
        self._playing: tuple[str, Thread] | None = None

    def fill(self) -> None:
        """Start again with sample runs of the last week. Deletes everything else in the database."""
        delete_old_records(self._database, days=-1)  # also what was written just now
        SettingsRepository(self._database).delete_all()
        chance = random.Random(7)  # noqa: S311  (always the same runs)
        now = datetime.now(UTC)
        for number, minutes in enumerate(_minutes_ago(chance)):
            script = _SCRIPTS[number % len(_SCRIPTS)]
            self._play(script, uuid4().hex, _Past(now - timedelta(minutes=minutes)))

    def play(self) -> str:
        """Play the showcase as if it happened now, and return its run ID. Only one plays at a time."""
        with self._lock:
            if self._playing and self._playing[1].is_alive():
                return self._playing[0]
            run_id = uuid4().hex
            started = _Live().now()
            thread = Thread(target=self._play, args=(SHOWCASE, run_id, _Live()), daemon=True)
            thread.start()
            self._playing = run_id, thread
            # The browser opens the page of the run next, so it must exist.
            while not self._tasks.for_run(run_id) and _Live().now() - started < timedelta(
                seconds=2
            ):
                time.sleep(0.02)
            return run_id

    def _play(self, script: Script, run_id: str, clock: _Past | _Live) -> None:
        tasks: dict[str, Task] = {}
        trace = _Trace(self._audit, run_id)
        for step in script.steps:
            match step:
                case Begin():
                    trace.begin(step.agent, clock.now())
                    task = Task(
                        run_id=run_id,
                        agent=step.agent,
                        goal=step.goal or script.question,
                        status=TaskStatus.RUNNING,
                        created_at=clock.now(),
                        started_at=clock.now(),
                    )
                    self._tasks.add(task)
                    tasks[step.agent] = task
                case End():
                    trace.end(step, clock.now())
                    change = {
                        "status": step.status,
                        "error_type": step.error_type,
                        "finished_at": clock.now(),
                    }
                    ended = tasks[step.agent].model_copy(update=change)
                    self._tasks.update(ended, expected=TaskStatus.RUNNING)
                case Model():
                    start = clock.now()
                    clock.wait(step.seconds)
                    trace.call(step, start, clock.now())
                    self._audit.record(
                        ModelCallRecord(
                            run_id=run_id,
                            model=MODEL,
                            status=ModelCallStatus.OK,
                            queue_wait_s=0,
                            duration_s=step.seconds,
                            prompt_tokens=step.tokens_in,
                            output_tokens=step.tokens_out,
                            finished_at=clock.now(),
                        )
                    )
                case Tool():
                    start = clock.now()
                    clock.wait(step.seconds)
                    trace.call(step, start, clock.now())
                    failed = step.error_type is not None
                    self._audit.record_tool_call(
                        ToolCallRecord(
                            run_id=run_id,
                            agent=step.agent,
                            tool=step.name,
                            status=ToolCallStatus.ERROR if failed else ToolCallStatus.OK,
                            duration_s=step.seconds,
                            args=json.dumps(dict(step.args)),
                            error_type=step.error_type,
                            finished_at=clock.now(),
                        )
                    )
                case Flag():
                    self._audit.record_critic_flag(
                        CriticFlag(
                            run_id=run_id,
                            kind=step.kind,
                            detail=step.detail,
                            email_id=_email_id(run_id)
                            if step.kind is CriticFlagKind.WITHHELD
                            else None,
                            created_at=clock.now(),
                        )
                    )
        if script.briefing:
            self._save_briefing(run_id, clock.now())

    def _save_briefing(self, run_id: str, now: datetime) -> None:
        """Only for the sender and subject of the flagged email."""
        result = EmailResult(
            answer="Made up.",
            items=[],
            sources=[_HOSTILE.model_copy(update={"email_id": _email_id(run_id)})],
            confidence=Confidence.HIGH,
            left_out=0,
        )
        BriefingRepository(self._database).save(
            Briefing(
                day=now.astimezone().date(),
                created_at=now,
                run_id=run_id,
                days=2,
                overview=None,
                email=result,
            )
        )


def _span_id() -> str:
    return uuid4().hex[:16]


def _email_id(run_id: str) -> str:
    """Another email in each run, so that the overview counts them all."""
    return f"{_HOSTILE.email_id}-{run_id[:8]}"


def _minutes_ago(chance: random.Random) -> Iterator[int]:
    """Some runs on each of the last seven days, the newest last."""
    for day in reversed(range(7)):
        times = {
            day * 24 * 60 + chance.randrange(12, 9 * 60) for _ in range(chance.randrange(3, 9))
        }
        yield from sorted(times, reverse=True)
