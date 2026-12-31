import base64
import io
import json
from collections.abc import Callable
from typing import Any

import docx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from factory import llm, schemas
from factory.db import Run, session
from factory.runner import Runner
from factory.settings import get_settings
from factory.state import new_state

from .conftest import Driver

Drive = Callable[..., Driver]


def sse(client: TestClient, rid: str, **headers: str) -> list[dict[str, Any]]:
    res = client.get(f"/api/runs/{rid}/events?once=true", headers=headers)
    assert res.headers["content-type"].startswith("text/event-stream")
    return [json.loads(ln[6:]) for ln in res.text.splitlines() if ln.startswith("data: ")]


def test_health_and_registry(client: TestClient) -> None:
    assert client.get("/api/health").json()["status"] == "ok"
    assert len(client.get("/api/agents").json()["stations"]) == 24


def test_sse_replays_only_missed_events(drive: Drive) -> None:
    d = drive(research="off")
    d.wait()
    every = sse(d.c, d.rid)
    assert every[0]["type"] == "station.started" and every[0]["station"] == 1
    assert every == d.events
    middle = every[len(every) // 2]["id"]
    assert sse(d.c, d.rid, **{"Last-Event-ID": str(middle)}) == [e for e in every if e["id"] > middle]


def test_a_gate_accepts_one_answer(drive: Drive) -> None:
    d = drive(research="off")
    d.wait()
    q = d.payload()["question"]
    body = {"qid": q["qid"], "action": "skip"}
    codes = [d.c.post(f"/api/runs/{d.rid}/grill/answer", json=body).status_code for _ in range(3)]
    assert codes[0] == 202 and all(c in (409, 422) for c in codes[1:])
    assert d.gate("gate3", action="client_approved", approver="x").status_code == 409


def test_gate1_limits(drive: Drive) -> None:
    d = drive()
    d.until("gate1")
    c = d.payload()["candidates"]
    six = [{**c[0], "name": f"Product {j}", "url": f"https://p{j}.example.org"} for j in range(6)]
    assert d.gate("gate1", action="approve", competitors=six).status_code == 422
    assert d.gate("gate1", action="approve", competitors=[c[0]] * 3).status_code == 422
    bad = {**c[0], "url": "javascript:alert(1)"}
    assert d.gate("gate1", action="approve", competitors=[*c[:2], bad]).status_code == 422

    assert len(c) >= 2
    assert d.gate("gate1", action="approve", competitors=c[:2]).status_code == 202


def test_gate2_edits_and_send_back(drive: Drive) -> None:
    d = drive(research="off")
    d.until("gate2")
    qs = d.payload()["questions"]
    assert d.gate("gate2", action="approve", questions=qs[:1]).status_code == 422
    assert d.gate("gate2", action="send_back", step=3).status_code == 422
    assert d.gate("gate2", action="send_back", step=16, note="Shorter").status_code == 202
    d.until("gate2")
    qs = d.payload()["questions"]
    original = qs[-1]["text"]
    qs[0]["text"] = "Edited wording?"
    assert d.gate("gate2", action="approve", questions=qs[::-1], markdown="# Mine").status_code == 422
    assert d.gate("gate2", action="approve").status_code == 202
    d.until("client")
    packet = d.c.get(f"/api/client/{d.project['client_token']}").json()
    assert packet["questions"][-1]["text"] == original
    assert d.c.get(f"/api/projects/{d.pid}/briefs/1").json()["markdown"] != "# Mine"


def test_client_link_shows_only_the_packet(drive: Drive) -> None:
    d = drive(research="off")
    d.until("client")
    packet = d.c.get(f"/api/client/{d.project['client_token']}").json()
    assert set(packet) == {
        "title", "open", "answered", "round", "summary", "confirmed", "questions", "ideas",
    }  # fmt: skip
    assert set(packet["questions"][0]) == {"id", "text", "why", "options"}
    assert d.c.get("/api/client/wrong").status_code == 404
    assert d.answer_client(round=9).status_code == 422


def test_run_survives_a_restart_at_a_gate(drive: Drive) -> None:
    d = drive(research="off")
    d.wait()
    before = d.payload()["question"]["qid"]
    second = Runner()  # a new process would build exactly this
    assert second.state(d.rid)["grill"]["current"]["qid"] == before  # type: ignore[index]
    gate = second.pending(d.rid)
    assert gate
    second.resolve(d.rid, gate.id, {"qid": before, "action": "skip", "answer": None, "has_authority": False})
    second.join()
    assert d.wait() == "grill" and d.payload()["question"]["qid"] == "Q2"


def test_failed_station_can_be_retried(drive: Drive, monkeypatch: pytest.MonkeyPatch) -> None:
    from factory import stations

    def boom(*_: Any) -> str:
        raise llm.AgentError("The model provider returned an error")

    with monkeypatch.context() as m:
        m.setitem(stations.STATIONS, 15, boom)
        failing = Runner()
        d = drive(research="off")
        d.wait()
        d.c.app.state.runner, original = failing, d.c.app.state.runner  # type: ignore[attr-defined]
        d.grill(lambda q: {"action": "stop"})
        assert d.wait() == "failed"
        d.c.app.state.runner = original  # type: ignore[attr-defined]
    assert d.events[-1]["type"] == "station.failed" and d.events[-1]["station"] == 15
    assert d.c.post(f"/api/runs/{d.rid}/retry").status_code == 202
    d.until("gate2")
    assert d.c.post(f"/api/runs/{d.rid}/retry").status_code == 422


def test_exports(drive: Drive) -> None:
    d = drive(research="off")
    d.until("gate2")
    url = f"/api/projects/{d.pid}/export"
    assert d.c.post(url, json={"format": "md"}).status_code == 409
    d.until("completed")
    assert "Acceptance criteria" in d.c.post(url, json={"format": "md"}).text
    assert d.c.post(url, json={"format": "csv"}).text.lstrip("\ufeff").startswith("id,title")
    assert isinstance(d.c.post(url, json={"format": "json", "what": "slices"}).json(), list)
    assert "requirements" in d.c.post(url, json={"format": "json"}).json()
    newer = d.c.post(f"/api/projects/{d.pid}/runs", json={"research": "off"})
    assert newer.status_code == 201
    archive = d.c.post(url, params={"run_id": d.rid}, json={"what": "state", "format": "json"})
    assert archive.status_code == 200 and archive.json()["baseline"]["type"] == "client_approved"


def test_shared_demo_rejects_live_override_with_models_configured(client, monkeypatch):
    cfg = get_settings()
    monkeypatch.setattr(cfg, "mock_only", True)
    monkeypatch.setattr(cfg, "llm_mode", "live")
    monkeypatch.setattr(cfg, "model_cheap", "configured/provider")
    project = client.post("/api/projects", json={"title": "Shared demo", "raw_text": "Plan a library."}).json()
    url = f"/api/projects/{project['id']}/runs"
    assert client.post(url, json={"llm_mode": "live"}).status_code == 403
    assert client.get(f"/api/projects/{project['id']}").json()["latest_run"] is None
    admitted = client.post(url, json={"research": "off"})
    assert admitted.status_code == 201 and admitted.json()["options"]["llm_mode"] == "mock"


def upload(client: TestClient, name: str, raw: bytes) -> Any:
    f = {"name": name, "content_base64": base64.b64encode(raw).decode()}
    return client.post("/api/projects", json={"title": "Files", "files": [f]})


def test_uploads(client: TestClient) -> None:
    buf = io.BytesIO()
    doc = docx.Document()
    doc.add_paragraph("Members must book a class online.")
    doc.save(buf)
    res = upload(client, "../../notes.docx", buf.getvalue())
    assert res.status_code == 201
    source = client.get(f"/api/projects/{res.json()['id']}").json()["source"]
    assert source["documents"][0]["text"].strip() == "Members must book a class online."
    stored = list((get_settings().artifacts / res.json()["id"]).iterdir())
    assert len(stored) == 1 and stored[0].suffix == ".docx"
    assert upload(client, "run.exe", b"MZ").status_code == 422
    assert upload(client, "broken.pdf", b"nope").status_code == 422
    assert upload(client, "big.txt", b"a" * 6_000_000).status_code == 422
    assert client.post("/api/projects", json={"title": "Empty"}).status_code == 422


def live_state() -> dict[str, Any]:
    return new_state("T", "", [], {"research": "off", "innovation": False, "tech_review": False}, "live")


def test_live_mode_repairs_bad_json_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "model_cheap", "test/model")
    replies = iter(["not json", '```json\n{"queries": ["a"]}\n```'])
    monkeypatch.setattr(llm, "_complete", lambda *_: next(replies))
    assert llm.ask(live_state(), "query_planner", schemas.QueryOut, {}).queries == ["a"]
    monkeypatch.setattr(llm, "_complete", lambda *_: "still not json")
    with pytest.raises(llm.AgentError, match="invalid data twice"):
        llm.ask(live_state(), "query_planner", schemas.QueryOut, {})


def test_live_mode_stops_at_the_cost_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "model_cheap", "test/model")
    s = live_state()
    s["meta"]["usage"]["cost_usd"] = 99.0
    with pytest.raises(llm.AgentError, match="cost limit"):
        llm.ask(s, "query_planner", schemas.QueryOut, {})
    monkeypatch.setattr(get_settings(), "model_cheap", "")
    with pytest.raises(llm.AgentError, match="MODEL_CHEAP"):
        llm.ask(live_state(), "query_planner", schemas.QueryOut, {})


def test_every_llm_station_has_a_prompt() -> None:
    from factory.settings import get_registry

    for s in get_registry().stations:
        if s.prompt:
            assert len(llm.load_prompt(s.prompt)) > 200


def test_interrupted_run_is_recovered(drive: Drive) -> None:
    d = drive(research="off")
    d.wait()
    with session() as s:
        s.execute(update(Run).where(Run.id == d.rid).values(status="running"))
    fresh = Runner()
    fresh.recover()
    fresh.join()
    assert d.wait() == "grill"


def test_foreign_session_cannot_read_project_or_run(drive: Drive) -> None:
    d = drive(research="off")
    assert d.wait() == "grill"
    other = TestClient(d.c.app)
    assert other.get("/api/projects").json() == []
    assert other.get(f"/api/projects/{d.pid}").status_code == 404
    for suffix in ("", "/state", "/log", "/gates", "/events?once=true"):
        assert other.get(f"/api/runs/{d.rid}{suffix}").status_code == 404
    assert d.c.get(f"/api/projects/{d.pid}").status_code == 200


def test_expiring_client_grant_and_csrf(drive: Drive, monkeypatch: pytest.MonkeyPatch) -> None:
    d = drive(research="off")
    d.until("client")
    monkeypatch.setattr(get_settings(), "judge_mode", True)
    assert d.c.get("/api/client/" + d.project["client_token"]).status_code == 404
    grant = d.c.get(f"/api/projects/{d.pid}").json()["client_token"]
    path = "/api/client/" + grant
    assert d.c.get(path).json()["open"]
    assert d.c.post(path + "/answers", json={}).status_code == 403
    with session() as db:
        from factory.db import Gate

        db.execute(update(Gate).where(Gate.grant_token == grant).values(opened_at="2000-01-01T00:00:00+00:00"))
    assert d.c.get(path).status_code == 404


def test_reject_disguised_upload(client: TestClient) -> None:
    assert upload(client, "note.md", b"%PDF-1.4").status_code == 422
    assert upload(client, "note.png", b"canary").status_code == 422


def test_ready_fails_closed_in_unconfigured_judge_mode(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get("/api/ready").status_code == 200
    monkeypatch.setattr(get_settings(), "judge_mode", True)
    res = client.get("/api/ready")
    assert res.status_code == 503 and not res.json()["checks"]["configuration"]
    assert client.get("/api/health").status_code == 200


def test_recover_initial_and_committed_answer(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    runner = client.app.state.runner  # type: ignore[attr-defined]
    with monkeypatch.context() as m:
        m.setattr(runner, "_spawn", lambda *_: None)
        d = Driver(client, research="off")
    runner.capacity.release()  # the interrupted submission never reached its worker
    fresh = Runner()
    try:
        fresh.recover()
        fresh.join()
        assert d.wait() == "grill"
        with monkeypatch.context() as m:
            m.setattr(runner, "_spawn", lambda *_: None)
            d.grill(lambda _: {"action": "skip"})
        runner.capacity.release()
        fresh.recover()
        fresh.join()
        assert d.wait() == "grill" and d.payload()["question"]["qid"] == "Q2"
        assert sum(e["type"] == "station.started" and e["station"] == 1 for e in d.events) == 1
    finally:
        fresh.close()


def test_queue_refusal_before_persistence(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import threading

    runner = client.app.state.runner  # type: ignore[attr-defined]
    runner.join()
    monkeypatch.setattr(runner, "capacity", threading.BoundedSemaphore(0))
    project = client.post("/api/projects", json={"title": "Busy", "raw_text": "Track revisions."}).json()
    url = f"/api/projects/{project['id']}"
    res = client.post(url + "/runs", json={})
    assert res.status_code == 429 and res.headers["retry-after"]
    assert client.get(url).json()["latest_run"] is None


def test_three_waves_of_isolated_sessions_and_double_submits(client: TestClient) -> None:
    from concurrent.futures import ThreadPoolExecutor

    def launch(index: int) -> Driver:
        c = TestClient(client.app)
        d = Driver(c, text=f"Plan the revision workflow for team {index}.", research="off")
        assert d.wait() == "grill"
        return d

    def submit(d: Driver) -> int:
        return d.c.post(f"/api/runs/{d.rid}/grill/answer", json={"action": "skip", "qid": "Q1"}).status_code

    with ThreadPoolExecutor(max_workers=10) as pool:
        for wave in range(3):
            projects = list(pool.map(launch, range(5 * wave, 5 * wave + 5)))
            races = [(pool.submit(submit, d), pool.submit(submit, d)) for d in projects]
            for i, (a, b) in enumerate(races):
                codes = sorted((a.result(), b.result()))
                assert codes[0] == 202 and codes[1] in (409, 422)
                d = projects[i]
                assert d.wait() == "grill" and d.payload()["question"]["qid"] == "Q2"
                assert d.c.get(f"/api/runs/{projects[i - 1].rid}/log").status_code == 404
                assert [p["id"] for p in d.c.get("/api/projects").json()] == [d.pid]
                d.c.close()
