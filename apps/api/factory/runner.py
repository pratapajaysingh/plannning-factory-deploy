"""Runs the workflow in background threads and survives restarts through the checkpointer."""

import sqlite3
import threading
import time
from collections import defaultdict
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import Any

import structlog
from langgraph.types import Command
from sqlalchemy import select, update

from .db import Gate, Project, Run, now, session
from .events import Emitter
from .gates import GateError
from .graph import StationFailure, build_graph
from .llm import AgentError
from .performance import active_run, meter
from .settings import get_settings

log = structlog.get_logger()


def make_checkpointer() -> Any:
    url = get_settings().db_url
    if url.startswith("sqlite"):
        from langgraph.checkpoint.sqlite import SqliteSaver

        path = url.removeprefix("sqlite:///").removesuffix(".db") + ".checkpoints.db"
        conn = sqlite3.connect(path, check_same_thread=False, timeout=30)
        conn.execute("PRAGMA synchronous=NORMAL")  # safe with WAL, which setup() switches on
        saver = SqliteSaver(conn)
        saver.setup()
        return saver
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg import Connection
    from psycopg.rows import dict_row

    dsn = url.replace("postgresql+psycopg://", "postgresql://")
    link: Any = Connection.connect(dsn, autocommit=True, prepare_threshold=0, row_factory=dict_row)
    pg = PostgresSaver(link)
    pg.setup()
    return pg


class Runner:
    def __init__(self) -> None:
        self.saver = make_checkpointer()
        self.graph = build_graph(self.saver)
        self.pool = ThreadPoolExecutor(max_workers=5, thread_name_prefix="factory")
        self.capacity = threading.BoundedSemaphore(20)
        self.guard = threading.Lock()
        self.closed = False
        self.locks: dict[str, threading.Lock] = defaultdict(threading.Lock)
        self.jobs: set[Future[None]] = set()

    def _config(self, run_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": run_id}, "recursion_limit": 600, "max_concurrency": 4}

    def _spawn(self, run_id: str, value: Any) -> None:
        with self.guard:
            job = self.pool.submit(self._execute, run_id, value)
            self.jobs.add(job)
        job.add_done_callback(self._done)

    def _done(self, job: Future[None]) -> None:
        with self.guard:
            self.jobs.discard(job)
        self.capacity.release()

    def admit(self, run: Run) -> bool:
        if not self.capacity.acquire(blocking=False):
            return False
        try:
            with session() as s:
                s.add(run)
            self._spawn(run.id, {"s": run.initial_state, "explored": []})
        except Exception:
            self.capacity.release()
            raise
        return True

    def _set(self, run_id: str, status: str, error: str | None = None) -> None:
        with session() as s:
            s.execute(update(Run).where(Run.id == run_id).values(status=status, error=error))

    def _execute(self, run_id: str, value: Any) -> None:
        with self.locks[run_id]:  # an answer can arrive before the previous step has fully paused
            if get_settings().mock_only:
                with session() as db:
                    options = db.scalar(select(Run.options).where(Run.id == run_id))
                if options and options.get("llm_mode") == "live":
                    self._set(run_id, "failed", "Live runs are disabled in this demo.")
                    return
            started = time.monotonic()
            self._set(run_id, "running")
            try:
                token = active_run.set(run_id)
                try:
                    self.graph.invoke(value, self._config(run_id))
                    waiting = self.graph.get_state(self._config(run_id)).next
                finally:
                    try:
                        meter(machine_ms=round(1000 * (time.monotonic() - started)))
                    finally:
                        active_run.reset(token)
            except Exception as exc:
                cause = exc.__cause__ if isinstance(exc, StationFailure) else exc
                log.error("run_failed", run_id=run_id, kind=type(cause).__name__)
                error = str(exc) if isinstance(exc, AgentError) else type(exc).__name__
                if isinstance(exc, StationFailure):
                    Emitter(run_id).emit("station.failed", station=exc.station, error=error, **exc.attempt)
                else:
                    self._set(run_id, "failed", error)
                return
            if waiting:
                with session() as db:
                    db.execute(update(Run).where(Run.id == run_id, Run.status == "running").values(status="waiting"))
                gate = self.pending(run_id)
                Emitter(run_id).emit("run.paused", reason=gate.name if gate else "waiting")
            else:
                self._set(run_id, "completed")

    def start(self, run_id: str, state: dict[str, Any]) -> None:
        self.capacity.acquire()
        self._spawn(run_id, {"s": state, "explored": []})

    def pending(self, run_id: str) -> Gate | None:
        with session() as s:
            return s.scalar(
                select(Gate).where(Gate.run_id == run_id, Gate.status == "pending").order_by(Gate.id.desc())
            )

    def resolve(self, run_id: str, gate_id: int, answer: dict[str, Any]) -> None:
        """Exactly one answer wins, even if two browser tabs submit at the same time."""
        with session() as s:
            result: Any = s.execute(
                update(Gate)
                .where(Gate.id == gate_id, Gate.run_id == run_id, Gate.status == "pending")
                .values(status="resolved", resolution=answer, resolved_at=now())
            )
            if result.rowcount != 1:
                raise GateError("Someone already answered this.")
            s.execute(update(Run).where(Run.id == run_id).values(status="queued"))
        self.capacity.acquire()
        self._spawn(run_id, Command(resume=answer))

    def retry(self, run_id: str) -> None:
        """Run the failed station again from the last saved step."""
        with session() as s:
            result: Any = s.execute(
                update(Run).where(Run.id == run_id, Run.status == "failed").values(status="running", error=None)
            )
            if result.rowcount != 1:
                raise GateError("Only a failed run can be tried again.")
        self.capacity.acquire()
        self._spawn(run_id, None)

    def state(self, run_id: str) -> dict[str, Any] | None:
        values = self.graph.get_state(self._config(run_id)).values
        return values.get("s") if values else None

    def recover(self) -> None:
        """After a restart, continue runs that were cut off in the middle of a station."""
        with session() as s:
            ids = list(
                s.scalars(
                    select(Run.id)
                    .join(Project)
                    .where(Project.owner.is_not(None), Run.status.in_(("running", "queued")))
                )
            )
        for run_id in ids:
            if self.state(run_id) is None:
                with session() as s:
                    initial = s.scalar(select(Run.initial_state).where(Run.id == run_id))
                if initial:
                    self.start(run_id, initial)
                else:
                    self._set(run_id, "failed", "Missing initial checkpoint. Migration required.")
                continue
            resolved = self._answer_not_applied(run_id)
            self.capacity.acquire()
            self._spawn(run_id, Command(resume=resolved) if resolved else None)

    def _answer_not_applied(self, run_id: str) -> dict[str, Any] | None:
        """The gate was answered, but the server stopped before the workflow used the answer."""
        tasks = self.graph.get_state(self._config(run_id)).tasks
        waiting_on = next((i.value["gate"] for t in tasks for i in t.interrupts), None)
        if not waiting_on or self.pending(run_id):
            return None
        with session() as s:
            return s.scalar(
                select(Gate.resolution)
                .where(Gate.run_id == run_id, Gate.name == waiting_on, Gate.status == "resolved")
                .order_by(Gate.id.desc())
            )

    def join(self, timeout: float = 30) -> None:
        with self.guard:
            jobs = list(self.jobs)
        wait(jobs, timeout=timeout)

    def close(self) -> None:
        self.closed = True
        self.pool.shutdown(wait=True)
        self.saver.conn.close()
        self.locks.clear()
