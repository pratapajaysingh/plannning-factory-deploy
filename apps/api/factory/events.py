"""Append-only event log. Every UI change comes from a row written here."""

import threading
from typing import Any

from sqlalchemy import select

from .db import Run, RunEvent, session
from .diagnostics import report
from .settings import get_registry

EVENT_TYPES = (
    "station.started", "station.progress", "station.completed", "station.failed", "station.skipped",
    "crate.created", "crate.moved", "crate.status_changed", "gate.opened", "gate.resolved", "loop.retry",
    "quest.updated", "phase.updated", "score.updated", "run.completed", "run.paused",
)  # fmt: skip
_write_lock = threading.Lock()


class Emitter:
    def __init__(self, run_id: str) -> None:
        self.run_id = run_id

    def emit(self, etype: str, **data: Any) -> None:
        assert etype in EVENT_TYPES, etype
        # One writer at a time keeps ids in commit order, so a reader never skips an event.
        with _write_lock, session() as s:
            # The UI offers Retry as soon as it sees this event.
            if etype == "station.failed" and not data.get("retrying") and (run := s.get(Run, self.run_id)):
                run.status, run.error, run.station = "failed", data["error"], data["station"]
            s.add(RunEvent(run_id=self.run_id, type=etype, data=data))

        if etype.startswith("station.") or etype == "loop.retry":
            station = get_registry().station(data["station"])
            safe = {
                k: data[k] for k in ("station", "duration_ms", "tokens", "cost_usd", "cost_unavailable") if k in data
            }
            report(etype, agent=station.name, **safe)

    def quest(self, title: str, following: str, phase: int) -> None:
        self.emit("quest.updated", title=title, description=f"Next: {following}", phase=phase)
        with session() as s:
            if run := s.get(Run, self.run_id):
                run.quest = {"title": title, "description": f"Next: {following}", "phase": phase}


def event_json(e: RunEvent) -> dict[str, Any]:
    return {**e.data, "id": e.id, "run_id": e.run_id, "ts": e.ts, "type": e.type}


def events_after(run_id: str, after: int, limit: int = 500) -> list[dict[str, Any]]:
    with session() as s:
        rows = s.scalars(
            select(RunEvent).where(RunEvent.run_id == run_id, RunEvent.id > after).order_by(RunEvent.id).limit(limit)
        )
        return [event_json(e) for e in rows]


def restore_handoff_usage(run_id: str, meta: dict[str, Any]) -> None:
    """Fold charges from unsuccessful invocations into the accepted checkpoint."""
    cursor = meta.get("handoff_usage_event", 0)
    with session() as db:
        rows = list(db.scalars(
            select(RunEvent).where(
                RunEvent.run_id == run_id, RunEvent.id > cursor,
                RunEvent.type.in_(("station.failed", "station.completed")),
                RunEvent.data["station"].as_integer().in_((23, 24)),
            ).order_by(RunEvent.id)
        ))  # fmt: skip
    # Old checkpoints lack a cursor. Their latest successful invocation already
    # includes its automatic attempts. Use only later legacy attempt receipts.
    last_success = max(
        (row.id for row in rows if row.type == "station.completed" and row.data["station"] == 24), default=0
    )
    usage = meta["usage"]
    for row in rows:
        delta = row.data.get("handoff_usage")
        if (
            delta is None
            and row.data["station"] == 24
            and not cursor
            and row.id > last_success
            and not row.data.get("handoff_recovery")
        ):
            delta = row.data
        if delta is not None:
            usage["tokens"] += delta.get("tokens", 0)
            usage["cost_usd"] = round(usage["cost_usd"] + delta.get("cost_usd", 0), 6)
            usage["unpriced_calls"] = usage.get("unpriced_calls", 0) + delta.get(
                "unpriced_calls", int(bool(delta.get("cost_unavailable")))
            )
            meta["handoff_usage_event"] = row.id
