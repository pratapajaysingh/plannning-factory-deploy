"""Run-level measurements survive node retries. Waiting at a human interrupt is excluded."""

from contextvars import ContextVar
from typing import Any

from sqlalchemy import update

from .db import Run, session

active_run: ContextVar[str | None] = ContextVar("active_run", default=None)


def meter(**increments: int) -> None:
    run_id = active_run.get()
    if run_id:
        with session() as db:
            db.execute(
                update(Run).where(Run.id == run_id).values({k: getattr(Run, k) + v for k, v in increments.items()})
            )


def performance(run: Run) -> dict[str, Any]:
    measured = run.metered_responses > 0 and run.metered_responses == run.model_attempts
    live = run.options.get("llm_mode") == "live"
    complete = run.status == "completed" and live
    return {
        "machine_seconds": run.machine_ms / 1000,
        "model_attempts": run.model_attempts,
        "reported_tokens": run.reported_tokens if run.metered_responses else None,
        "unmetered_attempts": run.model_attempts - run.metered_responses,
        "within_target": (run.machine_ms <= 300_000 and run.reported_tokens <= 40_000)
        if complete and measured and run.machine_ms
        else None,
    }
