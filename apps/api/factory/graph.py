"""The LangGraph workflow: 24 stations, 4 gates, 3 capped retry loops and parallel explorers."""

import copy
import operator
import secrets
import time
from collections.abc import Callable
from contextlib import nullcontext
from typing import Annotated, Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt
from sqlalchemy import select, update

from . import game, gates, render, rules, stations
from .db import Brief, Gate, Run, StateSnapshot, now, session
from .diagnostics import report, trace, visit
from .events import Emitter, restore_handoff_usage
from .llm import (
    AgentError,
    GenerationDeadline,
    InvalidModelOutput,
    RecoverableError,
    ServiceUnavailable,
    TransientProviderError,
    handoff_budget,
    handoff_generation_seconds,
)
from .performance import active_run
from .settings import get_settings, get_thresholds

State = dict[str, Any]


class Flow(TypedDict):
    s: State
    explored: Annotated[list[dict[str, Any]], operator.add]


Node = Callable[[Flow, RunnableConfig], dict[str, Any]]


def run_id_of(config: RunnableConfig) -> str:
    return str(config["configurable"]["thread_id"])


# ---------- Shared station behavior ----------


def _begin(n: int, s: State, em: Emitter, **extra: Any) -> float:
    started = time.monotonic()
    visit(em.run_id, n)
    report("visit.start")
    with session() as db:
        db.execute(update(Run).where(Run.id == em.run_id).values(station=n))
    em.emit("station.started", station=n, at=now(), attempt_id=trace.get()["visit"], **extra)
    phase, _ = game.progress(s, n)
    title, following = game.QUESTS[n]
    em.quest(title, following, phase)
    pulls = game.PULLS.get(n, set())
    for cid, c in s["crates"].items():
        if (c["kind"] in pulls or ("approved" in pulls and c["status"] == "approved_scope")) and c["at"] != n:
            em.emit("crate.moved", crate_id=cid, from_station=c["at"], to_station=n)
            c["at"] = n
    if s["meta"]["llm_mode"] == "mock" and (delay := get_settings().mock_station_delay_ms):
        time.sleep(delay / 1000)
    return started


def sync_crates(s: State, em: Emitter, at: int) -> None:
    fresh = game.crates_for(s)
    for cid, c in fresh.items():
        old = s["crates"].get(cid)
        if old is None:
            em.emit("crate.created", crate_id=cid, status=c["status"], label=c["label"], at_station=at)
            s["crates"][cid] = {**c, "at": at}
        else:
            if old["status"] != c["status"]:
                em.emit("crate.status_changed", crate_id=cid, **{"from": old["status"], "to": c["status"]})
            old.update(c)


def _finish(n: int, s: State, em: Emitter, t0: float, summary: str, before: dict[str, Any], **extra: Any) -> None:
    report("visit.end", elapsed=time.monotonic() - t0)
    sync_crates(s, em, n)
    em.emit("station.completed", station=n, summary=summary, **_attempt_metrics(s, t0, before), **extra)
    _publish_progress(s, em, n)
    save_snapshot(s, em.run_id, n)


def _attempt_metrics(s: State, t0: float, before: dict[str, Any]) -> dict[str, Any]:
    usage = s["meta"]["usage"]
    return {
        "duration_ms": round((time.monotonic() - t0) * 1000),
        "tokens": usage["tokens"] - before["tokens"],
        "cost_usd": round(usage["cost_usd"] - before["cost_usd"], 6),
        "cost_unavailable": usage.get("unpriced_calls", 0) > before.get("unpriced_calls", 0),
    }


def _publish_progress(s: State, em: Emitter, n: int, finished: bool = False) -> None:
    phase, pct = game.progress(s, n, finished)
    s["meta"]["pct"] = max(pct, s["meta"]["pct"])  # retries never move the bar backwards
    em.emit("phase.updated", phase=phase, pct=s["meta"]["pct"])
    score = game.score(s)
    if score != s["score"]:
        s["score"] = score
        em.emit("score.updated", **score)


def save_snapshot(s: State, run_id: str, station: int | None) -> None:
    with session() as db:
        last = db.scalar(
            select(StateSnapshot.version)
            .where(StateSnapshot.run_id == run_id)
            .order_by(StateSnapshot.version.desc())
            .limit(1)
        )
        db.add(StateSnapshot(run_id=run_id, version=(last or 0) + 1, station=station, state=copy.deepcopy(s)))


def save_brief(s: State, run_id: str) -> None:
    b = s["brief"]
    change: dict[str, Any] = next((c for c in s["changelog"] if c["version"] == b["version"]), {})
    with session() as db:
        row = db.scalar(select(Brief).where(Brief.run_id == run_id, Brief.version == b["version"]))
        if row:
            row.markdown, row.changelog = b["markdown"], change
        else:
            project = db.scalar(select(Run.project_id).where(Run.id == run_id))
            assert project
            db.add(
                Brief(
                    project_id=project,
                    run_id=run_id,
                    version=b["version"],
                    markdown=b["markdown"],
                    changelog=change,
                )
            )


class StationFailure(AgentError):
    """Carry the station to the runner so Retry appears only after the run has stopped."""

    def __init__(self, station: int, cause: Exception, **attempt: Any) -> None:
        self.station = station
        self.attempt = attempt
        super().__init__(str(cause) if isinstance(cause, AgentError) else type(cause).__name__)


def station(n: int) -> Node:
    fn = stations.STATIONS[n]

    def node(g: Flow, config: RunnableConfig) -> dict[str, Any]:
        s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
        stage = {"stage": "pre_client"} if n == 19 else {}
        # A split review cache lives only for this exact checkpoint invocation.
        live_review = n == 24 and s["meta"]["llm_mode"] == "live"
        live_handoff = n in (23, 24) and s["meta"]["llm_mode"] == "live"
        parts: dict[str, Any] = {}
        retry_budget = max(0, get_settings().max_retries)
        attempts = 1 + min(2 if live_review else 1, retry_budget)
        deadline = time.monotonic() + attempts * handoff_generation_seconds(s) if live_handoff else None
        if (n == 24 or live_handoff) and active_run.get() == em.run_id:
            restore_handoff_usage(em.run_id, s["meta"])
        usage_event = s["meta"].get("handoff_usage_event")
        invocation_usage = dict(s["meta"]["usage"])
        for automatic_retry in range(attempts):
            before = dict(s["meta"]["usage"])
            t0 = _begin(n, s, em, **stage)
            attempt = {"attempt_id": trace.get()["visit"], **stage}
            try:
                with handoff_budget(deadline) if deadline is not None else nullcontext():
                    summary = stations.s24_handoff_qa(s, em, parts) if live_review and automatic_retry else fn(s, em)
            except Exception as exc:
                invalid_queries = n == 7 and isinstance(exc, InvalidModelOutput)
                transient_handoff = live_handoff and isinstance(
                    exc, (GenerationDeadline, TransientProviderError, ServiceUnavailable)
                )
                retryable = invalid_queries or transient_handoff or (n == 24 and isinstance(exc, GenerationDeadline))
                out_of_time = deadline is not None and time.monotonic() >= deadline - 1
                exhausted = automatic_retry + 1 == attempts or out_of_time
                if invalid_queries and automatic_retry + 1 == attempts:
                    exc = InvalidModelOutput(f"Sanitizer exhausted automatic recovery. Last attempt: {exc}")
                if parts:
                    # Persist useful partial findings on the attempt event, never as a QA verdict.
                    attempt["partial_issues"] = [
                        {"step": step, "message": issue}
                        for review in parts.values()
                        for step, issues in ((22, review.prd_issues), (23, review.issues))
                        for issue in issues
                    ]
                failure = exc
                if transient_handoff and exhausted:
                    reason = "time budget reached" if out_of_time else "retry limit reached"
                    failure = AgentError(f"Station {n} automatic recovery exhausted ({reason}). Last attempt: {exc}")
                failed = StationFailure(n, failure, **attempt, **_attempt_metrics(s, t0, before))
                if n == 24 or live_handoff:
                    failed.attempt["handoff_recovery"] = True
                if exhausted or not retryable:
                    if n == 24 or live_handoff:
                        usage = s["meta"]["usage"]
                        failed.attempt["handoff_usage"] = {
                            "tokens": usage["tokens"] - invocation_usage["tokens"],
                            "cost_usd": round(usage["cost_usd"] - invocation_usage["cost_usd"], 6),
                            "unpriced_calls": usage.get("unpriced_calls", 0)
                            - invocation_usage.get("unpriced_calls", 0),
                        }
                    raise failed from exc
                em.emit("station.failed", station=n, error=str(failed), retrying=True, **failed.attempt)
                # Retry the station from its accepted input, retaining the failed attempt's usage.
                usage = s["meta"]["usage"]
                s = copy.deepcopy(g["s"])
                s["meta"]["usage"] = usage
            else:
                break
        if n in (17, 21):
            save_brief(s, em.run_id)
        if n == 19:
            attempt["passed"] = s["qa"]["passed"]
        if (n == 24 or live_handoff) and usage_event is not None:
            s["meta"]["handoff_usage_event"] = usage_event
        if n == 24:
            failed_checks = [c for c in s["qa"]["handoff"] if not c["passed"]]
            attempt["passed"] = not failed_checks
            attempt["issues"] = [{"step": c["step"], "message": f"{c['label']}. {c['detail']}"} for c in failed_checks]
        _finish(n, s, em, t0, summary, before, **attempt)
        return {"s": s}

    return node


# ---------- Gates ----------


def open_gate(name: str) -> Node:
    def node(g: Flow, config: RunnableConfig) -> dict[str, Any]:
        em = Emitter(run_id_of(config))
        payload = gates.payload_for(name, g["s"])
        with session() as db:
            pending = db.scalar(
                select(Gate).where(Gate.run_id == em.run_id, Gate.name == name, Gate.status == "pending")
            )
            if pending:
                return {}
            grant = secrets.token_urlsafe(32) if name == "client" else None
            db.add(Gate(run_id=em.run_id, name=name, payload=payload, grant_token=grant))
        title, following = game.GATE_QUESTS[name]
        em.quest(title, following, game.progress(g["s"], _GATE_STATION[name])[0])
        em.emit("gate.opened", gate=name, payload=payload)
        return {}

    return node


_GATE_STATION = {
    "grill": 4,
    "gate1": 8,
    "originality": 14,
    "gate2": 19,
    "client": 20,
    "gate3": 21,
    "gate4": 24,
}


def wait_gate(name: str, apply: Callable[[State, dict[str, Any], Emitter], None]) -> Node:
    def node(g: Flow, config: RunnableConfig) -> dict[str, Any]:
        answer = interrupt({"gate": name})  # the run pauses here and is saved until someone answers
        s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
        apply(s, answer, em)
        who = answer.get("approver") or answer.get("respondent") or "PM"
        em.emit("gate.resolved", gate=name, by=who, action=answer.get("action", "answered"))
        sync_crates(s, em, _GATE_STATION[name])
        save_snapshot(s, em.run_id, None)
        return {"s": s}

    return node


def _apply_grill(s: State, a: dict[str, Any], em: Emitter) -> None:
    stations.apply_grill_answer(s, a)


def _apply_gate1(s: State, a: dict[str, Any], em: Emitter) -> None:
    s["research"]["competitors"] = a["competitors"]
    if not a["competitors"]:
        research = s["research"]
        discovery = research.get("discovery", {}).get("status")
        reasons = {
            "no_queries": "No usable search queries were available.",
            "empty": "No comparable product found. Search returned no results.",
            "filtered": "Search returned results, but none met the fit criteria.",
            "partial": "Discovery was incomplete because some queries failed.",
        }
        selected_none = bool(research["candidates"])
        reason = (
            "No products selected for review."
            if selected_none
            else reasons.get(discovery, "No comparable product found.")
        )
        research.update(reason=reason, synthesis=None, outcome="not_selected" if selected_none else "no_results")


def after_gate1(g: Flow) -> str:
    return "n9" if g["s"]["research"]["competitors"] else "skip"


def _apply_originality(s: State, a: dict[str, Any], em: Emitter) -> None:
    report = s["innovation"]["originality_report"]
    flagged = {p["idea"] for p in report["problems"] if "idea" in p}
    directions = {p["direction"] for p in report["problems"] if "direction" in p}
    inn = s["innovation"]
    for i in inn["ideas"]:
        # The parity problem names no idea: drop every "adopt" idea in that case.
        too_common = any(p.keys() == {"reason"} for p in report["problems"]) and i["bucket"] == "adopt"
        if i["status"] == "suggested" and (i["id"] in flagged or too_common):
            i["status"] = "blocked"
    inn["design_directions"] = [d for d in inn["design_directions"] if d["name"] not in directions]
    inn["feedback"] = []


def _apply_gate2(s: State, a: dict[str, Any], em: Emitter) -> None:
    if a["action"] == "send_back":
        s["qa"]["next"] = a["step"]
        s["qa"]["feedback"] = {str(a["step"]): [a["note"] or "The PM asked for another draft."]}
        s["qa"].pop("previous_failure", None)
        s["qa"]["retries"]["qa"] = 0  # a person asked for this, so the automatic counter starts again
        return
    s["qa"]["next"] = None
    s["questions"] = a["questions"]
    s["brief"]["markdown"] = a["markdown"]
    if a.get("override"):
        s["qa"]["brief_override"] = True
        s["qa"]["brief_override_record"] = {"by": a["approver"], "reason": a["note"]}
    save_brief(s, em.run_id)


def _apply_client(s: State, a: dict[str, Any], em: Emitter) -> None:
    s["pending_answers"] = a


def _apply_gate3(s: State, a: dict[str, Any], em: Emitter) -> None:
    stations.approve_baseline(s, a)
    save_brief(s, em.run_id)
    # The sorting gate: anything that is not approved goes to the reference shelf.
    sync_crates(s, em, 21)
    for cid, c in s["crates"].items():
        if c["status"] != "approved_scope" and c["at"] != game.SHELF:
            em.emit("crate.moved", crate_id=cid, from_station=c["at"], to_station=game.SHELF)
            c["at"] = game.SHELF
    _publish_progress(s, em, 21)


def _apply_gate4(s: State, a: dict[str, Any], em: Emitter) -> None:
    s["qa"]["next"] = None
    s["qa"]["handoff_override"] = bool(a.get("override"))
    if a.get("override"):
        s["qa"]["handoff_override_record"] = {"by": a["approver"], "reason": a["note"]}
    if a["action"] == "request_changes":
        feedback = s["qa"]["feedback"]
        feedback["23"] = [*feedback.get("23", []), a["note"]]
        s["qa"]["next"] = 22 if feedback.get("22") else 23
        s["qa"]["retries"]["handoff"] = 0


# ---------- Station 4: one question per loop ----------


def grill(g: Flow, config: RunnableConfig) -> dict[str, Any]:
    s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
    before = dict(s["meta"]["usage"])
    t0 = time.monotonic()
    if not s["grill"]["started"]:
        s["grill"]["started"] = True
        t0 = _begin(4, s, em)
        s["grill"]["usage_start"] = before
    try:
        s["grill"]["current"] = stations.next_grill_question(s)
    except Exception as exc:
        raise StationFailure(4, exc) from exc
    if s["grill"]["current"] is None:
        _finish(4, s, em, t0, stations.s4_grill_summary(s), s["grill"].pop("usage_start", before))
    else:
        em.emit("station.progress", station=4, message=f"Question {s['grill']['current']['qid'][1:]}")
        save_snapshot(s, em.run_id, 4)
    return {"s": s}


# ---------- Station 9: parallel explorers ----------


def explore_start(g: Flow, config: RunnableConfig) -> dict[str, Any]:
    s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
    s["research"]["batch"] += 1
    s["research"]["started_at"] = _begin(9, s, em)
    return {"s": s}


def explore_fan_out(g: Flow) -> list[Send]:
    return [Send("explore_one", {"s": g["s"], "competitor": c}) for c in g["s"]["research"]["competitors"]]


def explore_one(g: dict[str, Any], config: RunnableConfig) -> dict[str, Any]:
    s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
    before = dict(s["meta"]["usage"])
    visit(em.run_id, 9, g["competitor"].get("id"))
    name = g["competitor"]["name"]
    em.emit("station.progress", station=9, message=f"Studying {name}")
    try:
        result = stations.explore_one(s, g["competitor"])
    except RecoverableError as exc:
        result = {
            **g["competitor"],
            "access": "blocked",
            "reachable": False,
            "error": str(exc),
            "features": [],
            "flow": [],
            "flow_basis": "inferred",
            "complaints": [],
            "palette": [],
        }
    except Exception as exc:
        raise StationFailure(9, exc) from exc
    em.emit("station.progress", station=9, message=f"{name}: {result.get('error') or result['access']}")
    used = {k: v - before.get(k, 0) for k, v in s["meta"]["usage"].items()}
    return {"explored": [{"batch": s["research"]["batch"], "result": result, "usage": used}]}


def explore_join(g: Flow, config: RunnableConfig) -> dict[str, Any]:
    s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
    before = dict(s["meta"]["usage"])
    done = [e for e in g["explored"] if e["batch"] == s["research"]["batch"]]
    order = {c["url"]: n for n, c in enumerate(s["research"]["competitors"])}
    if len(done) != len(order) or {e["result"]["url"] for e in done} != set(order):
        exc = AgentError("Incomplete Explorer batch")
        raise StationFailure(9, exc) from exc
    s["research"]["competitors"] = sorted((e["result"] for e in done), key=lambda c: order[c["url"]])
    for e in done:
        for k, v in e["usage"].items():
            s["meta"]["usage"][k] = s["meta"]["usage"].get(k, 0) + v
    blocked = sum(c["access"] == "blocked" for c in s["research"]["competitors"])
    note = f" {blocked} not reviewed." if blocked else ""
    summary = f"Studied {stations.plural(len(done) - blocked, 'product')} in parallel.{note}"
    _finish(9, s, em, s["research"].pop("started_at", time.monotonic()), summary, before)
    return {"s": s}


# ---------- Routing and capped retry loops ----------


def _retry(loop: str, station_id: int) -> Node:
    """Count one retry and tell the map about it. Routers make sure this never exceeds the cap."""

    def node(g: Flow, config: RunnableConfig) -> dict[str, Any]:
        s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
        s["qa"]["retries"][loop] += 1
        em.emit(
            "loop.retry", loop=loop, attempt=s["qa"]["retries"][loop], max=get_settings().max_retries,
            station=(s["qa"]["next"] if loop == "qa" else None) or station_id, reason=_reason(s, loop),
        )  # fmt: skip
        return {"s": s}

    return node


def _reason(s: State, loop: str) -> str:
    """What the guard caught, in words, so the map can say why work went back."""
    if loop == "originality":
        problems = (s["innovation"]["originality_report"] or {}).get("problems", [])
        return "; ".join(p["reason"] for p in problems)
    if loop == "handoff":
        return "; ".join(f"{c['label']}: {c['detail']}" for c in s["qa"]["handoff"] if not c["passed"])
    return "; ".join(i["message"] for i in s["qa"]["issues"])


def _can_retry(s: State, loop: str) -> bool:
    return int(s["qa"]["retries"][loop]) < get_settings().max_retries


def after_gaps(g: Flow) -> str:
    return "n15" if g["s"]["client_rounds"] else "n4"


def after_grill(g: Flow) -> str:
    return "grill_open" if g["s"]["grill"]["current"] else "n5"


def skip_optional(g: Flow, config: RunnableConfig) -> dict[str, Any]:
    em = Emitter(run_id_of(config))
    no_research = g["s"]["research"]["route"] == "skip"
    empty = not g["s"]["research"]["competitors"]
    reason = (
        g["s"]["research"]["reason"] if not g["s"]["research"]["synthesis"] else "Ideas were turned off for this run."
    )
    start = 7 if no_research else 9 if empty else 11
    for n in range(start, 15):
        em.emit("station.skipped", station=n, reason=reason)
    return {}


def after_router(g: Flow) -> str:
    return "n7" if g["s"]["research"]["route"] == "research" else "skip"


def after_synthesis(g: Flow) -> str:
    return "n11" if g["s"]["meta"]["options"]["innovation"] and g["s"]["research"]["synthesis"] else "skip"


def after_originality(g: Flow) -> str:
    s = g["s"]
    if s["innovation"]["originality_report"]["passed"]:
        return "n15"
    return "retry_ideas" if _can_retry(s, "originality") else "originality_open"


def after_verifier(g: Flow) -> str:
    s = g["s"]
    if s["qa"].get("stalled"):
        return "gate2_open"
    return "retry_brief" if not s["qa"]["passed"] and _can_retry(s, "qa") else "gate2_open"


def to_brief_step(g: Flow) -> str:
    return f"n{g['s']['qa']['next'] or 17}"


def after_gate2(g: Flow) -> str:
    return to_brief_step(g) if g["s"]["qa"]["next"] else "client_open"


def after_archivist(g: Flow) -> str:
    s = g["s"]
    rounds = s["client_rounds"]
    if s["research"]["stale"]:
        return "n6"
    blockers = {g["id"] for g in rules.blocking_gaps(s)}
    already_followed_up = {q.get("gap_id") for rnd in rounds[:-1] for q in rnd["questions"]}
    if blockers and (blockers - already_followed_up or rounds[-1].get("settled_count", 0)):
        return "n3"
    return "gate3_open"


def after_handoff(g: Flow) -> str:
    s = g["s"]
    failed = not all(c["passed"] for c in s["qa"]["handoff"])
    if failed:
        if s["qa"].get("repair_stall") or not _can_retry(s, "handoff"):
            return "gate4_open"
        return "retry_prd" if s["qa"]["feedback"].get("22") else "retry_slices"
    return "gate4_open" if s["meta"]["options"]["tech_review"] else "finish"


def after_gate4(g: Flow) -> str:
    return {22: "n22", 23: "n23"}.get(g["s"]["qa"]["next"], "finish")


def verify_baseline(g: Flow, config: RunnableConfig) -> dict[str, Any]:
    """Independently verify the approved revision, including the last answered packet."""
    s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
    before = dict(s["meta"]["usage"])
    t0 = _begin(19, s, em, stage="post_client")
    attempt = {"attempt_id": trace.get()["visit"], "stage": "post_client"}
    review = {**s, "questions": s["client_rounds"][-1]["questions"]}
    try:
        stations.s18_checker(review, em)
        stations.s19_verifier(review, em)
    except Exception as exc:
        raise StationFailure(19, exc, **attempt, **_attempt_metrics(s, t0, before)) from exc
    if not s["qa"]["passed"]:
        save_snapshot(s, em.run_id, 19)
        error = AgentError("Approved revision failed independent QA. Review the latest client decisions.")
        raise StationFailure(
            19, error, **attempt, **_attempt_metrics(s, t0, before), issues=s["qa"]["issues"], passed=False
        ) from error
    s["qa"]["verified_brief"] = rules.artifact_digest(s)
    _finish(19, s, em, t0, "Approved revision passed independent QA.", before, **attempt, passed=True)
    return {"s": s}


def finish(g: Flow, config: RunnableConfig) -> dict[str, Any]:
    s, em = copy.deepcopy(g["s"]), Emitter(run_id_of(config))
    if (get_settings().judge_mode or s["meta"]["llm_mode"] == "live") and not rules.verified_handoff(
        s, get_thresholds()["slices"]["min_layers"]
    ):
        raise AgentError("Handoff verification is incomplete.")
    s["prd"]["markdown"] = render.prd_markdown(s)
    _publish_progress(s, em, 24, finished=True)
    em.quest("Project planned", "Export the PRD and issues", 7)
    save_snapshot(s, em.run_id, None)
    stars = s["score"]["stars"]
    em.emit("run.completed", summary=f"{len(s['slices'])} issues are ready. You earned {stars} of 5 stars.")
    return {"s": s}


def build_graph(checkpointer: Any) -> Any:
    g: Any = StateGraph(Flow)
    for n in stations.STATIONS:
        g.add_node(f"n{n}", station(n))
    g.add_node("n4", grill)
    g.add_node("n9", explore_start)
    g.add_node("explore_one", explore_one)
    g.add_node("explore_join", explore_join)
    g.add_node("skip", skip_optional)
    g.add_node("verify_baseline", verify_baseline)
    g.add_node("finish", finish)
    g.add_node("retry_ideas", _retry("originality", 12))
    g.add_node("retry_brief", _retry("qa", 17))
    g.add_node("retry_slices", _retry("handoff", 23))
    g.add_node("retry_prd", _retry("handoff", 22))
    appliers = {
        "grill": _apply_grill, "gate1": _apply_gate1, "originality": _apply_originality, "gate2": _apply_gate2,
        "client": _apply_client, "gate3": _apply_gate3, "gate4": _apply_gate4,
    }  # fmt: skip
    for name, apply in appliers.items():
        g.add_node(f"{name}_open", open_gate(name))
        g.add_node(f"{name}_wait", wait_gate(name, apply))
        g.add_edge(f"{name}_open", f"{name}_wait")

    for a, b in [
        (START, "n1"), ("n1", "n2"), ("n2", "n3"), ("grill_wait", "n4"), ("n5", "n6"), ("skip", "n15"),
        ("n7", "n8"), ("n8", "gate1_open"), ("explore_one", "explore_join"),
        ("explore_join", "n10"), ("n11", "n12"), ("n12", "n13"), ("n13", "n14"), ("retry_ideas", "n12"),
        ("originality_wait", "n15"), ("n15", "n16"), ("n16", "n17"), ("n17", "n18"), ("n18", "n19"),
        ("client_wait", "n20"), ("n20", "n21"), ("gate3_wait", "verify_baseline"), ("verify_baseline", "n22"),
        ("n22", "n23"), ("n23", "n24"), ("retry_slices", "n23"), ("retry_prd", "n22"), ("finish", END),
    ]:  # fmt: skip
        g.add_edge(a, b)
    brief_steps = ["n15", "n16", "n17"]
    for src, route, targets in [
        ("n3", after_gaps, ["n4", "n15"]),
        ("n4", after_grill, ["grill_open", "n5"]),
        ("n6", after_router, ["n7", "skip"]),
        ("gate1_wait", after_gate1, ["n9", "skip"]),
        ("n9", explore_fan_out, ["explore_one"]),
        ("n10", after_synthesis, ["n11", "skip"]),
        ("n14", after_originality, ["n15", "retry_ideas", "originality_open"]),
        ("n19", after_verifier, ["retry_brief", "gate2_open"]),
        ("retry_brief", to_brief_step, brief_steps),
        ("gate2_wait", after_gate2, [*brief_steps, "client_open"]),
        ("n21", after_archivist, ["n3", "n6", "gate3_open"]),
        ("n24", after_handoff, ["retry_slices", "retry_prd", "gate4_open", "finish"]),
        ("gate4_wait", after_gate4, ["n22", "n23", "finish"]),
    ]:
        g.add_conditional_edges(src, route, targets)
    return g.compile(checkpointer=checkpointer)
