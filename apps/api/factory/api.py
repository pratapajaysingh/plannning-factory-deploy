"""REST and SSE endpoints."""

import asyncio
import hashlib
import json
import secrets
import tempfile
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from sqlalchemy import select
from sqlalchemy import text as sql_text

from . import gates, render, rules, schemas
from .db import Artifact, Brief, Gate, Project, Run, RunEvent, StateSnapshot, session
from .events import events_after, restore_handoff_usage
from .intake_files import UploadError, read_upload
from .llm import load_prompt
from .migrate import upgrade
from .performance import performance
from .runner import Runner
from .settings import get_registry, get_settings, get_thresholds
from .state import new_state


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    upgrade()
    app.state.runner = Runner()
    app.state.runner.recover()
    try:
        yield
    finally:
        app.state.runner.close()


_owner: ContextVar[str] = ContextVar("owner")


async def get_current_user(request: Request, response: Response) -> str:
    bearer = request.cookies.get("factory_session")
    if not bearer:
        bearer = secrets.token_urlsafe(32)
        if request.method == "POST" and request.url.path == "/api/projects":
            response.set_cookie(
                "factory_session",
                bearer,
                secure=get_settings().judge_mode,
                httponly=True,
                samesite="strict",
                max_age=86400,
            )
    owner = hashlib.sha256(bearer.encode()).hexdigest()
    _owner.set(owner)
    return owner


def get_runner(request: Request) -> Runner:
    runner: Runner = request.app.state.runner
    return runner


RunnerDep = Annotated[Runner, Depends(get_runner)]
router = APIRouter(prefix="/api", dependencies=[Depends(get_current_user)])
public = APIRouter(prefix="/api")


# ---------- Helpers ----------


def _project(pid: str) -> Project:
    with session() as s:
        p = s.get(Project, pid)
    if not p or p.owner != _owner.get():
        raise HTTPException(404, "This project does not exist.")
    return p


def _run(rid: str) -> Run:
    with session() as s:
        r = s.get(Run, rid)
    if not r:
        raise HTTPException(404, "This run does not exist.")
    _project(r.project_id)
    return r


def _latest_run(pid: str) -> Run | None:
    with session() as s:
        return s.scalar(select(Run).where(Run.project_id == pid).order_by(Run.created_at.desc(), Run.id).limit(1))


def _latest_state(rid: str) -> dict[str, Any] | None:
    with session() as s:
        return s.scalar(
            select(StateSnapshot.state).where(StateSnapshot.run_id == rid).order_by(StateSnapshot.id.desc()).limit(1)
        )


def _project_run_state(pid: str) -> tuple[Run, dict[str, Any]]:
    _project(pid)
    run = _latest_run(pid)
    state = _latest_state(run.id) if run else None
    if not run or not state:
        raise HTTPException(404, "This project has no results yet.")
    return run, state


def _project_state(pid: str) -> dict[str, Any]:
    return _project_run_state(pid)[1]


def _run_json(r: Run) -> dict[str, Any]:
    return {
        "performance": performance(r),
        "id": r.id, "project_id": r.project_id, "status": r.status, "options": r.options, "station": r.station,
        "quest": r.quest, "error": r.error, "created_at": r.created_at,
        "retry_eligible": r.status == "failed",
    }  # fmt: skip


def _project_json(p: Project) -> dict[str, Any]:
    run = _latest_run(p.id)
    grant = p.client_token
    if get_settings().judge_mode:
        with session() as db:
            grant = (
                db.scalar(
                    select(Gate.grant_token).where(
                        Gate.run_id == run.id, Gate.name == "client", Gate.status == "pending"
                    )
                )
                if run
                else None
            ) or ""
    return {
        "id": p.id, "title": p.title, "client_name": p.client_name, "created_at": p.created_at,
        "client_token": grant, "latest_run": _run_json(run) if run else None,
    }  # fmt: skip


def _resolve(runner: Runner, rid: str, name: str, data: dict[str, Any]) -> dict[str, str]:
    gate = runner.pending(rid)
    if not gate or gate.name != name:
        raise HTTPException(409, "This step is not waiting for an answer.")
    if name == "gate2" and data.get("action") == "send_back" and (event_id := data.get("review_event_id")) is not None:
        with session() as db:
            event = db.scalar(
                select(RunEvent)
                .where(RunEvent.run_id == rid, RunEvent.type.in_(("gate.opened", "gate.resolved")))
                .order_by(RunEvent.id.desc())
                .limit(1)
            )
        if not event or event.type != "gate.opened" or event.id != event_id or event.data["gate"] != name:
            raise HTTPException(409, "This review has changed. Wait for the latest draft before sending it back.")
    state = runner.state(rid)
    if state is None:
        raise HTTPException(409, "This run has no saved state.")
    runner.resolve(rid, gate.id, gates.validate(name, data, state))
    return {"status": "accepted"}


# ---------- Registry and projects ----------


@public.get("/health")
def health() -> dict[str, Any]:
    cfg = get_settings()
    return {"status": "ok", "llm_mode": cfg.llm_mode, "research_enabled": cfg.research_enabled}


@public.get("/ready")
def ready(runner: RunnerDep) -> Response:
    cfg = get_settings()
    checks = {"worker": not runner.closed, "database": False, "saver": False, "storage": False}
    try:
        with session() as db:
            checks["database"] = db.scalar(sql_text("SELECT 1")) == 1
        runner.saver.get_tuple({"configurable": {"thread_id": "__ready__"}})
        checks["saver"] = True
        with tempfile.TemporaryFile(dir=cfg.artifacts) as probe:
            probe.write(b"ok")
            probe.flush()
        checks["storage"] = True
    except Exception:
        pass
    checks["configuration"] = (
        cfg.llm_mode == "mock" or all(cfg.model_for(t) for t in ("cheap", "mid", "strong"))
    ) and (
        not cfg.judge_mode
        or (
            cfg.staging_admission
            and cfg.llm_mode == "live"
            and cfg.web_origin.startswith("https://")
            and cfg.db_url.startswith("postgresql+psycopg://")
            and (not cfg.research_enabled or bool(cfg.tavily_api_key))
        )
    )
    ok = all(checks.values())
    return JSONResponse(
        {"ready": ok, "checks": checks, "capture": "browser" if cfg.browser_enabled else "http"},
        status_code=200 if ok else 503,
    )


@router.get("/agents")
def agents() -> dict[str, Any]:
    return get_registry().model_dump()


@router.get("/agents/{station}/prompt")
def agent_prompt(station: int) -> dict[str, str]:
    if get_settings().judge_mode:
        raise HTTPException(403, "Prompt access is restricted.")
    found = next((s for s in get_registry().stations if s.id == station), None)
    if not found or not found.prompt:
        raise HTTPException(404, "This station does not use a prompt.")
    return {"prompt": load_prompt(found.prompt)}


@router.post("/projects", status_code=201)
def create_project(body: schemas.ProjectCreate) -> dict[str, Any]:
    if not body.raw_text.strip() and not body.files:
        raise HTTPException(422, "Paste the client's request or add a file.")
    if len(body.files) > get_thresholds()["uploads"]["max_files"]:
        raise HTTPException(422, "Too many files.")
    pid = uuid.uuid4().hex[:12]
    docs = [{"id": "request", "name": "Request", "text": body.raw_text}] if body.raw_text.strip() else []
    paths = []
    for n, f in enumerate(body.files, 1):
        text, path = read_upload(f, pid)
        docs.append({"id": f"file-{n}", "name": f.name, "text": text})
        paths.append(path)
    project = Project(
        owner=_owner.get(), id=pid, title=body.title.strip(), client_name=body.client_name.strip(),
        source={"documents": docs}, client_token=secrets.token_urlsafe(24),
    )  # fmt: skip
    with session() as s:
        s.add(project)
        s.flush()
        s.add_all(Artifact(project_id=pid, kind="upload", path=str(p)) for p in paths)
    return _project_json(project)


@router.get("/projects")
def list_projects() -> list[dict[str, Any]]:
    with session() as s:
        rows = list(
            s.scalars(
                select(Project).where(Project.owner == _owner.get()).order_by(Project.created_at.desc()).limit(200)
            )
        )
    return [_project_json(p) for p in rows]


@router.get("/projects/{pid}")
def get_project(pid: str) -> dict[str, Any]:
    p = _project(pid)
    return {**_project_json(p), "source": p.source}


# ---------- Runs ----------


@router.post("/projects/{pid}/runs", status_code=201)
def create_run(pid: str, body: schemas.RunCreate, runner: RunnerDep) -> dict[str, Any]:
    p = _project(pid)
    cfg = get_settings()
    mode = body.llm_mode or ("mock" if cfg.mock_only else cfg.llm_mode)
    if cfg.mock_only and mode != "mock":
        raise HTTPException(403, "Live runs are disabled in this demo.")
    if cfg.judge_mode and mode == "live" and not cfg.staging_admission:
        raise HTTPException(503, "Judge admission is closed until staging limits are verified.")
    if cfg.judge_mode and (body.inject or mode != cfg.llm_mode):
        raise HTTPException(403, "Run settings are locked.")
    if body.inject and mode != "mock":
        raise HTTPException(422, "Fault injection only works in mock mode.")
    current = _latest_run(pid)
    if current and current.status in ("queued", "running"):
        raise HTTPException(409, "This project already has a run in progress.")
    options = {**body.model_dump(exclude={"llm_mode"}), "llm_mode": mode}
    run = Run(id=uuid.uuid4().hex[:12], project_id=pid, options=options, quest={}, status="queued")
    run.initial_state = new_state(p.title, p.client_name, list(p.source["documents"]), options, mode)
    if not runner.admit(run):
        raise HTTPException(429, "Worker queue full.", headers={"Retry-After": "5"})
    return _run_json(run)


@router.get("/runs/{rid}")
def get_run(rid: str) -> dict[str, Any]:
    return _run_json(_run(rid))


@router.get("/runs/{rid}/state")
def get_state(rid: str) -> dict[str, Any]:
    run = _run(rid)
    state = _latest_state(rid)
    if state is None:
        raise HTTPException(404, "This run has no results yet.")
    if run.status == "failed" and run.station == 24:
        restore_handoff_usage(rid, state["meta"])
    return {**state, "idea_summary": rules.idea_summary(state)}


@router.post("/runs/{rid}/retry", status_code=202)
def retry_run(rid: str, runner: RunnerDep) -> dict[str, str]:
    run = _run(rid)
    if get_settings().mock_only and run.options.get("llm_mode") == "live":
        raise HTTPException(403, "Live runs are disabled in this demo.")
    runner.retry(rid)
    return {"status": "accepted"}


@router.get("/runs/{rid}/log")
def get_log(rid: str, after: int = 0) -> list[dict[str, Any]]:
    """The full event log as JSON, used by the timeline and by replays."""
    _run(rid)
    return _run_log(rid, after)


def _run_log(rid: str, after: int = 0) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while batch := events_after(rid, out[-1]["id"] if out else after):
        out += batch
    return out


@router.get("/runs/{rid}/events")
async def stream(
    rid: str,
    request: Request,
    after: int = 0,
    once: Annotated[bool, Query(description="Close the stream when all stored events are sent.")] = False,
    last_event_id: Annotated[str | None, Header()] = None,
) -> StreamingResponse:
    _run(rid)
    start = int(last_event_id) if last_event_id and last_event_id.isdigit() else after

    async def feed() -> AsyncIterator[str]:
        last, idle = start, 0.0
        yield "retry: 1500\n\n"
        while not await request.is_disconnected():
            batch = await asyncio.to_thread(events_after, rid, last)
            for e in batch:
                last = e["id"]
                yield f"id: {last}\nevent: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n"
            if batch:
                idle = 0
                continue
            if once:
                return
            await asyncio.sleep(0.2)
            idle += 0.2
            if idle >= 15:
                idle = 0
                yield ": keep-alive\n\n"

    headers = {"Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"}
    return StreamingResponse(feed(), media_type="text/event-stream", headers=headers)


# ---------- Gates ----------


@router.get("/runs/{rid}/gates")
def list_gates(rid: str) -> list[dict[str, Any]]:
    _run(rid)
    with session() as s:
        rows = s.scalars(select(Gate).where(Gate.run_id == rid, Gate.status == "pending"))
        return [{"gate": g.name, "payload": g.payload, "opened_at": g.opened_at} for g in rows]


@router.post("/runs/{rid}/gates/{gate}", status_code=202)
def resolve_gate(rid: str, gate: str, body: schemas.GatePayload, runner: RunnerDep) -> dict[str, str]:
    _run(rid)
    if gate not in ("gate1", "originality", "gate2", "gate3", "gate4"):
        raise HTTPException(404, "Unknown gate.")
    return _resolve(runner, rid, gate, body.model_dump())


@router.post("/runs/{rid}/grill/answer", status_code=202)
def grill_answer(rid: str, body: schemas.GrillAnswer, runner: RunnerDep) -> dict[str, str]:
    _run(rid)
    return _resolve(runner, rid, "grill", body.model_dump())


@router.post("/projects/{pid}/client-answers", status_code=202)
def client_answers(pid: str, body: schemas.ClientAnswers, runner: RunnerDep) -> dict[str, str]:
    _project(pid)
    run = _latest_run(pid)
    if not run:
        raise HTTPException(409, "This project has no run yet.")
    return _resolve(runner, run.id, "client", body.model_dump())


# ---------- Client portal (only what the client may see) ----------


def _client_run(token: str) -> tuple[Project, Run | None, int | None]:
    if get_settings().judge_mode:
        with session() as db:
            row = db.execute(
                select(Project, Run, Gate)
                .join_from(Project, Run)
                .join_from(Run, Gate)
                .where(
                    Gate.grant_token == token,
                    Gate.status == "pending",
                    Gate.name == "client",
                    Project.owner.is_not(None),
                )
            ).first()
            if not row or datetime.fromisoformat(row[2].opened_at) + timedelta(hours=24) <= datetime.now(UTC):
                raise HTTPException(404, "This link is invalid or expired.")
            return row[0], row[1], row[2].id
    p = _by_token(token)
    return p, _latest_run(p.id), None


def _by_token(token: str) -> Project:
    with session() as s:
        p = s.scalar(select(Project).where(Project.client_token == token))
    if not p:
        raise HTTPException(404, "This link is not valid.")
    return p


@public.get("/client/{token}")
def client_packet(token: str, runner: RunnerDep) -> dict[str, Any]:
    p, run, grant_id = _client_run(token)
    gate = runner.pending(run.id) if run else None
    state = _latest_state(run.id) if run else None
    if not state or not gate or gate.name != "client" or (grant_id and gate.id != grant_id):
        answered = bool(state and state["client_rounds"])
        return {"title": p.title, "open": False, "answered": answered}
    ideas = [{k: i[k] for k in ("id", "title", "description")} for i in rules.pending_ideas(state)]
    return {
        "title": p.title, "open": True, "answered": False, "round": len(state["client_rounds"]) + 1,
        "summary": render.for_client(state["brief"]["summary"]),
        "confirmed": [r["text"] for r in state["requirements"] if r["status"] in rules.CONFIRMED],
        "questions": [{k: q[k] for k in ("id", "text", "why", "options")} for q in state["questions"]],
        "ideas": ideas,
    }  # fmt: skip


@public.post("/client/{token}/answers", status_code=202)
def client_submit(token: str, body: schemas.ClientAnswers, runner: RunnerDep) -> dict[str, str]:
    _, run, grant_id = _client_run(token)
    if run is None:
        raise HTTPException(409, "No pending run.")
    if grant_id is not None:
        state = runner.state(run.id)
        if not state:
            raise HTTPException(409, "Client round unavailable.")
        runner.resolve(run.id, grant_id, gates.validate("client", body.model_dump(), state))
        return {"status": "accepted"}
    return _resolve(runner, run.id, "client", body.model_dump())


# ---------- Documents ----------


@router.get("/projects/{pid}/briefs")
def briefs(pid: str) -> list[dict[str, Any]]:
    _project(pid)
    run = _latest_run(pid)
    with session() as s:
        rows = s.scalars(select(Brief).where(Brief.run_id == (run.id if run else "")).order_by(Brief.version))
        return [{"version": b.version, "markdown": b.markdown, "changelog": b.changelog, "at": b.at} for b in rows]


@router.get("/projects/{pid}/briefs/{version}")
def brief(pid: str, version: int) -> dict[str, Any]:
    found = next((b for b in briefs(pid) if b["version"] == version), None)
    if not found:
        raise HTTPException(404, "This version does not exist.")
    return found


@router.get("/projects/{pid}/prd")
def prd(pid: str) -> dict[str, Any]:
    state = _project_state(pid)
    if not state["prd"]:
        raise HTTPException(404, "The PRD is written after the baseline is approved.")
    return dict(state["prd"])


@router.get("/projects/{pid}/slices")
def slices(pid: str) -> dict[str, Any]:
    state = _project_state(pid)
    return {
        "slices": state["slices"],
        "checks": state["qa"]["handoff"],
        "comment": state["qa"]["handoff_comment"],
    }


@router.get("/projects/{pid}/packet")
def packet(pid: str) -> dict[str, str]:
    return {"markdown": render.packet_markdown(_project_state(pid))}


@router.get("/projects/{pid}/screenshots/{name}")
def screenshot(pid: str, name: str) -> FileResponse:
    state = _project_state(pid)
    path = _screenshot_path(name)
    if not path or name not in {c.get("screenshot") for c in state["research"]["competitors"]}:
        raise HTTPException(404, "No such screenshot.")
    return FileResponse(path)


def _screenshot_path(name: str) -> Path | None:
    path = get_settings().artifacts / name
    if Path(name).name == name and path.is_file():
        return path
    return None


@router.post("/projects/{pid}/export")
def export(pid: str, body: schemas.ExportRequest, run_id: str | None = None) -> Response:
    if run_id is None:
        run, state = _project_run_state(pid)
    else:
        run = _run(run_id)
        selected_state = _latest_state(run.id) if run.project_id == pid else None
        if selected_state is None:
            raise HTTPException(404, "This project has no results for that run.")
        state = selected_state
    if body.format == "json" and body.what != "slices":
        if run.status != "completed":
            raise HTTPException(
                409, "Full-state download requires a completed handoff. Draft state is available in run diagnostics."
            )
        if rules.verified_handoff(state, get_thresholds()["slices"]["min_layers"]):
            handoff_status = "verified"
        elif rules.archived_handoff(state):
            handoff_status = "archived"
        elif (
            state["meta"]["llm_mode"] == "mock"
            and state["qa"].get("handoff_override")
            and not get_settings().judge_mode
        ):
            handoff_status = "mock-override"
        else:
            raise HTTPException(409, "This completed run has no verifiable handoff record.")
        filename = "state.json" if handoff_status == "verified" else f"state-{handoff_status}.json"
        if handoff_status != "verified":
            state = {
                **state,
                "export": {"handoff_status": handoff_status, "state_version": state["meta"].get("state_version")},
            }
        return Response(
            json.dumps(state, ensure_ascii=False, indent=2), media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}"', "X-Handoff-Status": handoff_status},
        )  # fmt: skip
    if get_settings().judge_mode and (
        run.status != "completed" or not rules.verified_handoff(state, get_thresholds()["slices"]["min_layers"])
    ):
        raise HTTPException(409, "Final export requires a verified, completed run.")
    if (
        (body.format == "csv" or body.what in ("slices", "issues", "prd"))
        and any(not c["passed"] for c in state["qa"]["handoff"])
        and not state["qa"].get("handoff_override")
    ):
        raise HTTPException(409, "Handoff QA checks failed. Approve with an override before exporting the backlog.")
    if (
        (body.format == "csv" or body.what in ("slices", "issues", "prd"))
        and state["meta"]["llm_mode"] == "live"
        and not rules.verified_handoff(state, get_thresholds()["slices"]["min_layers"])
    ):
        raise HTTPException(409, "Live backlog export requires current handoff verification.")
    if (body.format == "csv" or body.what in ("slices", "issues")) and not rules.backlog_exportable(state):
        detail = "Handoff QA has not checked the backlog." if state["slices"] else "The backlog has not been generated."
        raise HTTPException(409, detail)
    if body.format == "csv":
        name, text, kind = "issues.csv", render.issues_csv(state), "text/csv"
    elif body.format == "json":
        name = "slices.json"
        text, kind = json.dumps(state["slices"], ensure_ascii=False, indent=2), "application/json"
    elif body.what == "brief":
        if not state["brief"]["markdown"]:
            raise HTTPException(409, "The brief has not been written.")

        def screenshot_link(name: str) -> str | None:
            return f"/api/projects/{pid}/screenshots/{quote(name)}" if _screenshot_path(name) else None

        text = render.dashboard_brief_markdown(
            state,
            _run_log(run.id),
            screenshot_link,
            run_status=run.status,
            run_error=run.error,
            run_performance=performance(run),
        )
        name, kind = "brief.md", "text/markdown"
    else:
        prd_markdown = (state["prd"] or {}).get("markdown")
        if not isinstance(prd_markdown, str) or not prd_markdown.strip():
            raise HTTPException(409, "The PRD has not been generated.")
        text = prd_markdown
        if rules.backlog_exportable(state):
            text += "\n" + render.slices_markdown(state)
        name, kind = "PRD.md", "text/markdown"
    return Response(
        text.encode("utf-8-sig" if body.format == "csv" else "utf-8"),
        media_type=f"{kind}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def create_app() -> FastAPI:
    app = FastAPI(title="Planning Factory", lifespan=lifespan)

    @app.middleware("http")
    async def request_limits(request: Request, call_next: Any) -> Response:
        if request.method == "POST":
            if get_settings().judge_mode and request.headers.get("origin") != get_settings().web_origin:
                return JSONResponse({"detail": "Untrusted origin."}, status_code=403)
            length = request.headers.get("content-length", "")
            if not length.isdecimal() or len(length) > 10 or int(length) > 71 * 1024**2:
                return JSONResponse({"detail": "Invalid request size."}, status_code=413)
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in get_settings().web_origin.split(",")],
        allow_credentials=True,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Last-Event-ID"],
        expose_headers=["Content-Disposition"],
    )

    def rejected(_: Request, exc: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=422)

    app.add_exception_handler(gates.GateError, rejected)
    app.add_exception_handler(UploadError, rejected)
    app.include_router(public)
    app.include_router(router)
    return app


app = create_app()
