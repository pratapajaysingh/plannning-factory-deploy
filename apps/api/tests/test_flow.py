from collections.abc import Callable
from typing import Any

import pytest

from .conftest import Driver

Drive = Callable[..., Driver]


def of(events: list[dict[str, Any]], etype: str) -> list[dict[str, Any]]:
    return [e for e in events if e["type"] == etype]


def test_happy_path_lights_all_stations_and_earns_five_stars(drive: Drive) -> None:
    d = drive()
    d.until("completed")
    ev, s = d.events, d.state
    first: list[int] = []
    for e in of(ev, "station.started"):
        if e["station"] not in first:
            first.append(e["station"])
    assert first == list(range(1, 25))
    from factory import rules

    assert rules.coverage(s) == (1, []) and not rules.find_cycle(s["slices"])
    assert [e["id"] for e in ev] == sorted({e["id"] for e in ev})
    assert s["score"]["stars"] == 5, s["score"]
    assert ev[-1]["type"] == "run.completed"
    assert len(d.questions) >= 3 and all(q["recommended"] and q["evidence"] for q in d.questions)
    assert 3 <= len(s["client_rounds"][0]["questions"]) <= 7
    assert s["brief"]["version"] == 2 and s["changelog"][0]["changes"]
    assert len(s["slices"]) >= 5 and s["slices"][0]["tracer"] and s["slices"][0]["id"] == "S0"
    assert all(c["passed"] for c in s["qa"]["handoff"] + s["qa"]["checks"])
    assert [e["pct"] for e in of(ev, "phase.updated")] == sorted(e["pct"] for e in of(ev, "phase.updated"))
    assert of(ev, "phase.updated")[-1]["pct"] == 100


def test_later_question_changes_with_earlier_answer(drive: Drive) -> None:
    def ask(place: str) -> str:
        d = drive(research="off")
        for _ in range(3):
            assert d.wait() == "grill"
            d.grill(
                lambda q: {
                    "action": "answer",
                    "answer": place if "happen" in q["text"] else q["recommended"],
                    "has_authority": True,
                }
            )
        return str(d.questions[2]["text"])

    home, salon = ask("At the dog owner's home"), ask("At the groomer's salon")
    assert "travel" in home and "salon" in salon.lower() and home != salon


def test_ask_client_reaches_the_packet_and_pm_answers_need_authority(drive: Drive) -> None:
    d = drive(research="off")
    d.wait()
    d.grill(lambda q: {"action": "ask_client"})
    d.wait()
    d.grill(lambda q: {"action": "answer", "answer": "At home", "has_authority": False})
    d.wait()
    d.grill(lambda q: {"action": "stop"})
    assert d.wait() == "gate2"
    s = d.state
    asked = d.questions[0]["gap_id"]
    linked = {g for q in s["questions"] for x in s["decisions"] if x["id"] == q["decision_id"] for g in x["gap_ids"]}
    assert asked in linked
    pm = next(r for r in s["requirements"] if r["grill_ref"] == "Q2")
    assert pm["status"] == "proposed" and not pm["has_authority"] and not pm["evidence"]
    assert any(x["requirement_id"] == pm["id"] for x in s["decisions"])
    # Research was skipped: say so, make no market claims, and mark the stations as skipped.
    assert [e["station"] for e in of(d.events, "station.skipped")] == list(range(7, 15))
    assert "Market research was not part of this run" in s["brief"]["markdown"]


def test_fake_quote_is_caught_and_fixed(drive: Drive) -> None:
    d = drive(research="off", inject=["fake_quote"])
    d.until("gate2")
    checks = [e["summary"] for e in of(d.events, "station.completed") if e["station"] == 18]
    assert "failed" in checks[0] and "passed" in checks[1]
    assert len(of(d.events, "loop.retry")) == 1
    fake = next(r for r in d.state["requirements"] if "crypto" in r["text"])
    assert fake["status"] == "assumed" and not fake["evidence"]


def test_clone_fails_the_guard_then_passes(drive: Drive) -> None:
    d = drive(inject=["clone_idea"])
    d.until("gate2")
    guard = [e["summary"] for e in of(d.events, "station.completed") if e["station"] == 14]
    assert guard[0].startswith("Rejected") and "passed" in guard[1]
    assert [e["attempt"] for e in of(d.events, "loop.retry")] == [1]


def test_guard_stops_after_two_retries_and_asks_a_person(drive: Drive) -> None:
    d = drive(inject=["clone_idea_always"])
    d.until("originality")
    assert [e["attempt"] for e in of(d.events, "loop.retry")] == [1, 2]
    d.step("originality")
    d.until("gate2")
    clone = next(i for i in d.state["innovation"]["ideas"] if i["title"] == "Live van map")
    assert clone["status"] == "blocked"


def test_horizontal_slice_is_rejected_then_fixed(drive: Drive) -> None:
    d = drive(research="off", inject=["horizontal_slice"])
    d.until("gate4")
    qa = [e["summary"] for e in of(d.events, "station.completed") if e["station"] == 24]
    assert "end-to-end" in qa[0] and "100%" in qa[1]
    assert not any(x["title"] == "Build the DB" for x in d.state["slices"])


def test_client_answers_are_kept_word_for_word(drive: Drive) -> None:
    d = drive(research="off")
    d.until("client")
    assert d.answer_client("  Around \u201c30k\u201d, by June  ").status_code == 202
    d.until("gate3")
    s = d.state
    upgraded = [r for r in s["requirements"] if any(e["source_id"].startswith("client-") for e in r["evidence"])]
    assert upgraded and all(r["evidence"][0]["quote"] == "Around \u201c30k\u201d, by June" for r in upgraded)
    versions = d.c.get(f"/api/projects/{d.pid}/briefs").json()
    assert [b["version"] for b in versions] == [1, 2]
    assert versions[0]["markdown"] != versions[1]["markdown"] and versions[1]["changelog"]["changes"]


def test_two_unclear_rounds_then_provisional_baseline(drive: Drive) -> None:
    d = drive(research="off")
    d.until("client")
    d.answer_client("not sure")
    d.until("client")
    d.answer_client("not sure")
    assert d.wait() == "gate3"
    p = d.payload()
    assert p["escalated"] and p["blockers"]
    assert d.gate("gate3", action="client_approved", approver="Dana").status_code == 422
    assert d.gate("gate3", action="provisional", approver="Sam").status_code == 422
    assert d.c.get(f"/api/projects/{d.pid}/prd").status_code == 404
    ok = d.gate("gate3", action="provisional", approver="Sam", assumptions=["Budget is about $40,000"])
    assert ok.status_code == 202
    d.until("completed")
    s = d.state
    assert "Budget is about $40,000" in s["prd"]["markdown"]
    assert s["score"]["stars"] == 4
    approved = {r["id"] for r in s["requirements"] if r["status"] == "approved_scope"}
    assert {t for x in s["slices"] for t in x["traces"]} <= approved


def test_scope_change_marks_research_stale_and_runs_it_again(drive: Drive) -> None:
    d = drive()
    d.until("client")
    assert d.answer_client(scope_changed=True).status_code == 202
    assert d.wait() == "gate1"
    d.until("completed")
    assert sum(e["station"] == 9 for e in of(d.events, "station.started")) == 2
    assert d.state["score"]["stars"] == 5


def test_accepted_idea_keeps_its_origin_and_evidence(drive: Drive) -> None:
    d = drive()
    d.until("gate4")
    s = d.state
    r = next(r for r in s["requirements"] if r["from_idea"])
    assert r["origin"] == "suggested" and r["status"] == "approved_scope"
    assert r["approval"]["by"] == "Client" and r["approval"]["at"] and r["approval"]["response"]
    assert "Client's words" not in next(ln for ln in s["brief"]["markdown"].splitlines() if f"**{r['id']}**" in ln)


def test_other_requests_work_end_to_end(drive: Drive) -> None:
    text = "We want a website redesign for our bakery. Customers should order cakes online. Keep it cheap."
    d = drive(text=text, title="Bakery", research="off")
    d.until("completed")
    s = d.state
    assert "groom" not in s["prd"]["markdown"].lower() and "groom" not in s["brief"]["markdown"].lower()
    assert s["score"]["stars"] == 5
    assert any("order the cake" in case for issue in s["slices"] for case in issue["acceptance"])


def test_stock_mock_plans_distinct_roles_in_an_archive(drive: Drive) -> None:
    request = "Archivists create and edit collections, and curators remove exhibits. Archivists cannot remove exhibits."
    d = drive(text=request, title="Museum archive", research="off")
    d.until("gate4")
    cases = [case for issue in d.state["slices"] for case in issue["acceptance"]]
    assert any("an archivist" in case and "edit the collection" in case for case in cases)
    assert any("a curator" in case and "the exhibit disappears" in case for case in cases)
    assert any("an archivist" in case and "the exhibit stays unchanged" in case for case in cases)
    assert all(check["passed"] for check in d.state["qa"]["handoff"])
    d.until("completed")


@pytest.mark.parametrize("action", ["answer", "dont_know"])
def test_a_suggestion_to_ask_the_client_is_never_recorded(drive: Drive, action: str) -> None:
    d = drive(research="off")
    d.wait()
    while "client" not in d.payload()["question"]["recommended"].lower():
        d.grill(lambda q: {"action": "skip"})
        d.wait()
    gap = d.payload()["question"]["gap_id"]
    d.grill(lambda q: {"action": action, "answer": q["recommended"], "has_authority": True})
    d.wait()
    d.grill(lambda q: {"action": "stop"})
    d.wait()
    s = d.state
    assert next(e for e in s["grill"]["log"] if e["gap_id"] == gap)["action"] == "ask_client"
    assert not [r for r in s["requirements"] if r["from_gap"] == gap]


def test_handoff_retry_names_the_slicer_and_the_reason(drive: Drive) -> None:
    d = drive(research="off", inject=["horizontal_slice"])
    d.until("gate4")
    retry = of(d.events, "loop.retry")[-1]
    assert (retry["station"], retry["loop"]) == (23, "handoff")
    assert retry["reason"]


def test_hindi_yes_keeps_text_and_hindi_no_leaves_unconfirmed() -> None:
    from factory.state import new_state
    from factory.stations import requirement, s20_answer_integrator

    def run_answer(answer: str, options: list[str]) -> dict[str, Any]:
        s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": "App"}], {}, "mock")
        s["requirements"].append(requirement("R1", "Booking takes 30 mins", "internally_confirmed", category="feature"))
        s["decisions"] = [{"id": "D1", "title": "Confirm", "requirement_id": "R1", "gap_ids": [], "options": options}]
        s["questions"] = [{"id": "Q1", "decision_id": "D1", "text": "Confirm?", "why": "Check", "options": options}]
        s["pending_answers"] = {
            "respondent": "Client",
            "scope_changed": False,
            "answers": [{"question_id": "Q1", "answer": answer}],
            "idea_decisions": [],
        }
        s20_answer_integrator(s, lambda *a: None)
        return s["requirements"][0]

    opts = ["हाँ, यह सही है", "नहीं, इसे बदलें"]
    r_opt0 = run_answer("हाँ, यह सही है", opts)
    assert r_opt0["text"] == "Booking takes 30 mins" and r_opt0["status"] == "client_confirmed"

    r_yes = run_answer("हाँ", opts)
    assert r_yes["text"] == "Booking takes 30 mins" and r_yes["status"] == "client_confirmed"

    r_haan = run_answer("haan", opts)
    assert r_haan["text"] == "Booking takes 30 mins" and r_haan["status"] == "client_confirmed"

    r_no = run_answer("नहीं, इसे बदलें", opts)
    assert r_no["text"] == "Booking takes 30 mins" and r_no["status"] == "internally_confirmed"


def test_avoid_ideas_are_not_in_prd_non_goals() -> None:
    from factory.state import new_state
    from factory.stations import requirement, s22_prd

    s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": "App"}], {}, "mock")
    s["baseline"] = {
        "type": "client_approved",
        "version": 1,
        "approved_by": "Client",
        "requirement_ids": ["R1"],
        "assumptions": [],
    }
    s["requirements"].append(requirement("R1", "Core feature", "approved_scope", category="feature"))
    s["innovation"]["ideas"] = [
        {"id": "I1", "title": "Complex billing", "bucket": "avoid", "status": "suggested"},
        {"id": "I2", "title": "Dark mode", "bucket": "differentiator", "status": "suggested"},
    ]
    s22_prd(s, lambda *a: None)
    assert "Complex billing" not in s["prd"]["non_goals"]
    assert "Dark mode" in s["prd"]["non_goals"]


def test_prd_composer_receives_request_text_max_2000_chars(monkeypatch: pytest.MonkeyPatch) -> None:
    from factory import schemas, stations
    from factory.state import new_state

    long_request = "A" * 2500
    s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": long_request}], {}, "mock")
    s["baseline"] = {
        "type": "client_approved",
        "version": 1,
        "approved_by": "Client",
        "requirement_ids": ["R1"],
        "assumptions": [],
    }
    s["requirements"].append(stations.requirement("R1", "Core feature", "approved_scope", category="feature"))

    captured: dict[str, Any] = {}

    def fake_ask(state: Any, role: str, schema: Any, payload: dict[str, Any]) -> Any:
        captured.update(payload)
        return schemas.PrdOut(problem="p", users=["u"], goals=["g"], non_goals=[], metrics=["m"])

    monkeypatch.setattr(stations, "ask", fake_ask)
    stations.s22_prd(s, lambda *a: None)
    assert captured["request"] == "A" * 2000


def test_gate4_approval_with_failed_checks_requires_override() -> None:
    from factory import gates, graph, render
    from factory.state import new_state

    s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": "App"}], {}, "mock")
    s["qa"]["handoff"] = [{"id": "coverage", "title": "Every approved MVP requirement is covered", "passed": False}]

    with pytest.raises(gates.GateError):
        gates.validate("gate4", {"action": "approve"}, s)

    cleaned = gates.validate(
        "gate4", {"action": "approve", "override": True, "approver": "Dana", "note": "Accepted risk"}, s
    )
    assert cleaned["override"] is True
    graph._apply_gate4(s, cleaned, lambda *a, **kw: None)
    assert s["qa"]["handoff_override"] is True
    assert "override" in render.slices_markdown(s).lower()


def test_synthesizer_merges_matrix_and_drops_unknown_products(monkeypatch: pytest.MonkeyPatch) -> None:
    from factory import stations
    from factory.state import new_state

    s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": "App"}], {}, "mock")
    s["research"]["competitors"] = [
        {"name": "Alpha", "features": ["Step-by-step trace"], "flow": [], "flow_basis": "observed", "complaints": []},
        {
            "name": "Beta",
            "features": ["Execution trace viewer"],
            "flow": [],
            "flow_basis": "observed",
            "complaints": [],
        },
    ]

    def fake_ask(state: Any, role: str, schema: Any, payload: dict[str, Any]) -> Any:
        return schema(
            table_stakes=["Trace viewer"],
            features=["Step-by-step trace", "Execution trace viewer"],
            flow=["Open trace"],
            summary="Both offer tracing.",
            matrix=[{"feature": "Trace viewer", "products": ["Alpha", "Beta", "Ghost"]}],
        )

    monkeypatch.setattr(stations, "ask", fake_ask)
    stations.s10_synthesizer(s, lambda *a: None)
    assert s["research"]["synthesis"]["matrix"] == [
        {"feature": "Step-by-step trace", "products": ["Alpha"]},
        {"feature": "Execution trace viewer", "products": ["Beta"]},
    ]
    assert s["research"]["synthesis"]["table_stakes"] == []
    assert "Both offer tracing" not in s["research"]["synthesis"]["summary"]

    def fake_ask_empty(state: Any, role: str, schema: Any, payload: dict[str, Any]) -> Any:
        return schema(
            table_stakes=[],
            features=["Step-by-step trace"],
            flow=[],
            summary="Summary",
            matrix=[],
        )

    monkeypatch.setattr(stations, "ask", fake_ask_empty)
    stations.s10_synthesizer(s, lambda *a: None)
    assert s["research"]["synthesis"]["matrix"] == [{"feature": "Step-by-step trace", "products": ["Alpha"]}]


def test_explore_one_passes_review_snippets_and_handles_search_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from factory import schemas, stations
    from factory.state import new_state

    s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": "App"}], {}, "live")
    comp = {"name": "Acme", "url": "https://acme.example.com", "summary": "Tool"}

    monkeypatch.setattr(stations, "get_settings", lambda: SimpleNamespace(artifacts=None, tavily_api_key="key"))
    monkeypatch.setattr(
        stations,
        "browser_provider",
        lambda mode, artifacts: SimpleNamespace(
            capture=lambda url, hosts: {"access": "ok", "reachable": True, "palette": [], "text": "Acme page"}
        ),
    )

    seen_queries: list[list[str]] = []

    class StubSearch:
        def search(self, queries: list[str]) -> list[dict[str, str]]:
            seen_queries.append(queries)
            return [{"snippet": "Users complain about slow exports"}]

    monkeypatch.setattr(stations, "search_provider", lambda mode: StubSearch())

    captured: dict[str, Any] = {}

    def fake_ask(state: Any, role: str, schema: Any, payload: dict[str, Any]) -> Any:
        captured.update(payload)
        return schemas.ExplorerOut(features=["Trace"], flow=["Open"], flow_basis="observed", complaints=[])

    monkeypatch.setattr(stations, "ask", fake_ask)
    stations.explore_one(s, comp)
    assert seen_queries == [["Acme complaints reviews"]]
    assert captured["reviews"] == ["Users complain about slow exports"]

    class FailingSearch:
        def search(self, queries: list[str]) -> list[dict[str, str]]:
            raise RuntimeError("search down")

    monkeypatch.setattr(stations, "search_provider", lambda mode: FailingSearch())
    captured.clear()
    res = stations.explore_one(s, comp)
    assert res["reachable"] is True
    assert captured["reviews"] == []


def test_research_and_innovation_stations_pass_language(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from factory import schemas, stations
    from factory.state import new_state

    s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": "App"}], {}, "mock")
    s["meta"]["language"] = "hi"
    s["research"]["competitors"] = [
        {
            "name": "Alpha",
            "features": ["F1"],
            "flow": ["Step 1"],
            "flow_basis": "observed",
            "complaints": [],
            "palette": [],
        },
    ]
    s["research"]["synthesis"] = {
        "table_stakes": [],
        "features": [],
        "flow": [],
        "summary": "S",
        "matrix": [],
        "flow_basis": "observed",
    }
    s["innovation"]["ideas"] = [
        {"id": "I1", "title": "Idea", "description": "Desc", "bucket": "differentiator", "status": "suggested"}
    ]

    monkeypatch.setattr(
        stations,
        "browser_provider",
        lambda mode, artifacts: SimpleNamespace(
            capture=lambda url, hosts: {"access": "ok", "reachable": True, "palette": [], "text": "Page"}
        ),
    )

    seen: dict[str, str] = {}

    def fake_ask(state: Any, role: str, schema: Any, payload: dict[str, Any]) -> Any:
        if "language" in payload:
            seen[role] = payload["language"]
        if role == "explorer":
            return schemas.ExplorerOut(features=[], flow=[], flow_basis="observed", complaints=[])
        if role == "synthesizer":
            return schemas.SynthesisOut(table_stakes=[], features=[], flow=[], summary="S")
        if role == "abstractor":
            return schemas.AbstractOut(needs=[], pain_points=[])
        if role == "ideator":
            return schemas.IdeateOut(ideas=[], hero_title="", design_directions=[])
        if role == "critic":
            return schemas.CriticOut(scores=[])
        raise AssertionError(role)

    monkeypatch.setattr(stations, "ask", fake_ask)
    stations.explore_one(s, {"name": "Alpha", "url": "https://alpha.example.com", "summary": "S"})
    stations.s10_synthesizer(s, lambda *a: None)
    stations.s11_abstractor(s, lambda *a: None)
    stations.s12_ideator(s, lambda *a: None)
    stations.s13_critic(s, lambda *a: None)

    assert seen == {
        "explorer": "hi",
        "synthesizer": "hi",
        "abstractor": "hi",
        "ideator": "hi",
        "critic": "hi",
    }


def test_live_compacts_json_and_drops_string_schema_titles(monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from pydantic import BaseModel

    from factory import llm
    from factory.state import new_state

    class SampleOut(BaseModel):
        title: str

    s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": "App"}], {}, "live")
    captured: list[dict[str, Any]] = []

    def fake_complete(model: str, messages: list[dict[str, Any]], usage: dict[str, Any]) -> str:
        captured.extend(messages)
        return '{"title":"ok"}'

    monkeypatch.setattr(llm, "get_settings", lambda: SimpleNamespace(model_for=lambda tier: "test-model"))
    monkeypatch.setattr(llm, "get_thresholds", lambda: {"run": {"max_cost_usd": 1.0}})
    monkeypatch.setattr(llm, "_complete", fake_complete)

    out = llm._live(s, "scout", SampleOut, {"a": 1, "b": [2, 3]}, "fast")
    assert out.title == "ok"
    assert '{"a":1,"b":[2,3]}' in captured[1]["content"]
    schema_part = captured[0]["content"].split("nothing else:\n", 1)[1]
    assert '"properties":{"title":{"type":"string"}}' in schema_part
    assert '"SampleOut"' not in schema_part


def test_slim_omits_empty_fields() -> None:
    from factory.stations import requirement, slim

    r = requirement("R1", "Core feature", "approved_scope", category="feature", area="", from_idea=None)
    assert slim([r]) == [{"id": "R1", "text": "Core feature", "status": "approved_scope", "category": "feature"}]


def test_next_grill_question_sends_only_summary_and_table_stakes(monkeypatch: pytest.MonkeyPatch) -> None:
    from factory import schemas, stations
    from factory.state import new_state

    s = new_state("T", "Client", [{"id": "request", "name": "Request", "text": "App"}], {}, "mock")
    s["gaps"] = [{"id": "G1", "area": "users", "kind": "missing", "why": "Who?", "blocking": True, "resolved_by": None}]
    s["research"]["synthesis"] = {
        "summary": "Market summary",
        "table_stakes": ["Auth"],
        "features": ["Auth", "Export"],
        "flow": ["Login"],
        "matrix": [{"feature": "Auth", "products": ["Alpha"]}],
    }

    captured: dict[str, Any] = {}

    def fake_ask(state: Any, role: str, schema: Any, payload: dict[str, Any]) -> Any:
        captured.update(payload)
        return schemas.GrillOut(question=None)

    monkeypatch.setattr(stations, "ask", fake_ask)
    stations.next_grill_question(s)
    assert captured["research"] == {"summary": "Market summary", "table_stakes": ["Auth"]}


def test_registry_graph_contract() -> None:
    from factory import graph, stations
    from factory.settings import get_registry

    ids = set(range(1, 25))
    assert [a.id for a in get_registry().stations] == sorted(ids)
    assert set(stations.STATIONS) == ids - {4, 9}
    assert {f"n{i}" for i in ids} <= set(graph.build_graph(None).nodes)


@pytest.mark.parametrize("reason", ["disabled", "low confidence", "no results", "unreadable", "outage", "reviewed"])
def test_synthesis_requires_evidence(reason: str) -> None:
    from factory.graph import after_synthesis

    s: Any = {
        "research": {"synthesis": {"summary": "observed"} if reason == "reviewed" else None},
        "meta": {"options": {"innovation": True}},
    }
    assert after_synthesis({"s": s, "explored": []}) == ("n11" if reason == "reviewed" else "skip")
