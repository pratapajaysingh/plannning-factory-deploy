"""Walk stations 1 to 24 with fake events, for working on the map without the workflow.

Usage: python -m factory.fake_emitter [seconds per station]
"""

import sys
import time
import uuid

from . import game
from .db import Run, session
from .events import Emitter
from .seed import seed


def walk(delay: float) -> str:
    pid, rid = seed(), uuid.uuid4().hex[:12]
    with session() as s:
        s.add(Run(id=rid, project_id=pid, options={"fake": True}, quest={}, status="completed"))
    print(f"Open http://localhost:3000/projects/{pid}", flush=True)
    em = Emitter(rid)
    em.emit("crate.created", crate_id="R1", status="client_confirmed", label="Sample requirement", at_station=1)
    for n in range(1, 25):
        em.emit("station.started", station=n)
        em.quest(*game.QUESTS[n], phase=1)
        if n > 1:
            em.emit("crate.moved", crate_id="R1", from_station=n - 1, to_station=n)
        time.sleep(delay)
        em.emit("station.completed", station=n, summary="Done", duration_ms=round(delay * 1000))
        em.emit("phase.updated", phase=1, pct=round(n / 24 * 100))
    em.emit("run.completed", summary="Fake run finished.")
    return rid


if __name__ == "__main__":
    walk(float(sys.argv[1]) if len(sys.argv) > 1 else 1.0)
