import json
import sys
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from factory import rules, schemas, stations
from factory.db import RunEvent, session
from factory.events import restore_handoff_usage
from factory.llm import GenerationDeadline, RecoverableError, trace
from factory.settings import get_settings, get_thresholds
from tests.test_efficient import provider  # noqa: F401
from tests.test_evidence_improvements import project


def test_verifier_distinguishes_provisional_pm_and_client_resolution(monkeypatch):
    s = project()
    answer = "Only the shift supervisor may reopen a sealed inspection."
    s["source"]["documents"].append({"id": "client-round-question", "text": f"Who may reopen?\n{answer}"})
    r = stations.requirement(
        "inspection-rule",
        answer,
        "approved_scope",
        origin="client_confirmed",
        from_gap="permissions",
        grill_ref="provisional-pm",
        has_authority=False,
        evidence=[{"source_id": "client-round-question", "quote": answer}],
        approval={"by": "Client", "at": "now", "response": "Client baseline"},
    )
    s["requirements"] = [r]
    s["baseline"] = {"requirement_ids": [r["id"]], "type": "client_approved"}
    s["gaps"] = [{"id": "permissions", "resolved_by": r["id"]}]
    s["grill"]["log"] = [{"qid": "provisional-pm", "action": "answer", "has_authority": False, "answer": "Anyone"}]
    s["client_rounds"] = [
        {
            "round": 2,
            "respondent": "Client",
            "questions": [{"id": "round-question", "gap_id": "permissions", "decision_id": "permission-decision"}],
            "answers": [{"question_id": "round-question", "answer": answer}],
        }
    ]
    s["qa"]["checks"] = [{"id": "links", "passed": True, "step": 15, "label": "Links", "detail": ""}]

    def verify(_state, _prompt, schema, inputs):
        requirement = inputs["requirements"][0]
        assert requirement["authority_basis"] == "client_answer"
        assert "has_authority" not in requirement
        assert requirement["client_answer"]["answer"] == answer
        assert inputs["pm_grill_history"][0]["has_authority"] is False
        return schema(passed=True, issues=[])

    monkeypatch.setattr(stations, "ask", verify)
    original = rules.artifact_digest(s)
    stations.s19_verifier(s, None)
    assert s["qa"]["passed"] and rules.artifact_digest(s) == original
    s["client_rounds"][0]["answers"][0]["answer"] = "Someone else"
    assert "inspection-rule" in rules.ungrounded(s)


def item(sid, trace, criterion, tracer=False):
    return schemas.Slice(
        id=sid,
        title="Inspect an order",
        goal="Show a signed receipt",
        layers=["ui", "api"],
        traces=[trace],
        acceptance=[criterion],
        tracer=tracer,
    ).model_dump()


def test_repairs_keep_previous_trace_and_acceptance_across_qa_and_pm_requests(monkeypatch):
    s = project()
    texts = {"receipt": "Inspect a signed receipt", "export": "Export a signed receipt"}
    s["requirements"] = [stations.requirement(k, v, "approved_scope") for k, v in texts.items()]
    s["baseline"] = {"requirement_ids": list(texts)}
    s["prd"] = {}
    original = "Given an order, when inspected, then show its signature."
    added = "Given a receipt, when exported, then include the signature."
    other = "Given an order, when exported, then include its order number."
    s["slices"] = [item("receipt-work", "receipt", original, True), item("export-work", "export", other)]
    s["qa"].update(feedback={"23": ["Add signature to export"]}, handoff=[{"passed": True}], verified_final="old")
    replies = Mock(
        side_effect=[
            schemas.SliceRepairOut(slices=[item("export-work", "export", added)]),
            schemas.SliceRepairOut(slices=[item("export-work", "receipt", "Given A, when B, then C.")]),
        ]
    )
    monkeypatch.setattr(stations, "ask", replies)
    stations.s23_slicer(s, None)
    assert s["slices"][1]["acceptance"] == [other, added]
    assert not s["qa"]["handoff"] and not s["qa"].get("verified_final")
    s["qa"]["feedback"] = {"23": ["Clarify order lookup"]}
    stations.s23_slicer(s, None)
    assert s["slices"][0]["acceptance"] == [original]
    assert s["slices"][1]["acceptance"][:2] == [other, added]
    assert s["slices"][1]["traces"] == ["export", "receipt"]
    assert rules.coverage(s) == (1, [])
    assert replies.call_args.args[3]["existing_slices"][1]["acceptance"] == [other, added]
    previous = s["slices"]
    replies.side_effect = None
    replies.return_value = schemas.SliceRepairOut(remove_slices=["export-work"])
    with pytest.raises(RecoverableError, match="lose approved trace"):
        stations.s23_slicer(s, None)
    assert s["slices"] == previous


@pytest.mark.parametrize("failures", [1, 2])
def test_handoff_deadline_retries_only_review_and_meters_attempts(drive, monkeypatch, failures):
    d = drive(research="off")
    d.until("gate3")
    real_ask = stations.ask
    visits = 0

    def ask(s, prompt, schema, inputs):
        nonlocal visits
        if prompt == "handoff_qa":
            visits += 1
            s["meta"]["usage"]["tokens"] += 17 if visits <= failures else 5
            if visits <= failures:
                raise GenerationDeadline()
        return real_ask(s, prompt, schema, inputs)

    monkeypatch.setattr(stations, "ask", ask)
    d.step("gate3")
    if failures == 2:
        assert d.wait() == "failed"
        run = d.c.get(f"/api/runs/{d.rid}").json()
        assert run["station"] == 24 and run["retry_eligible"] and "deadline" in run["error"]
        draft = d.state
        assert draft["prd"] and draft["slices"] and not draft["qa"]["handoff"]
        assert d.c.post(f"/api/projects/{d.pid}/export", json={"what": "slices", "format": "json"}).status_code == 409
        assert d.c.post(f"/api/runs/{d.rid}/retry").status_code == 202
    d.until("completed")
    events = d.events
    for upstream in (1, 22, 23):
        assert sum(e["type"] == "station.started" and e["station"] == upstream for e in events) == 1
    handoff = [e for e in events if e.get("station") == 24]
    starts = [e["attempt_id"] for e in handoff if e["type"] == "station.started"]
    outcomes = [e for e in handoff if e["type"] in ("station.completed", "station.failed")]
    assert [e["attempt_id"] for e in outcomes] == starts
    assert [e["tokens"] for e in outcomes] == [17] * failures + [5]
    assert outcomes[0]["retrying"] and outcomes[-1]["passed"]
    assert all(e["duration_ms"] >= 0 for e in outcomes)
    assert d.state["qa"]["verified_final"] == rules.artifact_digest(d.state, final=True)
    run = d.c.get(f"/api/runs/{d.rid}").json()
    assert run["error"] is None and not run["retry_eligible"]


@pytest.mark.usefixtures("provider")
@pytest.mark.parametrize(
    "limit, expected_parts",
    [
        (0, ["full"]),
        (1, ["full", "prd", "backlog"]),
        (2, ["full", "prd", "backlog", "backlog"]),
        (5, ["full", "prd", "backlog", "backlog"]),
    ],
)
def test_live_handoff_api_retry_budget_and_checkpoint_resume(drive, monkeypatch, limit, expected_parts):
    monkeypatch.setattr(get_settings(), "max_retries", limit)
    original = stations.ask
    parts = []
    artifacts = []
    keys = ("brief", "baseline", "requirements", "client_rounds", "prd", "slices")
    deadlines = True

    def ask(s, name, schema, data):
        if name != "implementation_review":
            return original(s, name, schema, data)
        part = data.get("review_part", "full")
        parts.append(part)
        artifacts.append(deepcopy({key: s[key] for key in keys}))
        if deadlines and part != "prd":
            raise GenerationDeadline()
        return schema(comment="Reviewed", issues=[], prd_issues=[])

    monkeypatch.setattr(stations, "ask", ask)
    d = drive(text="Plan a dispatch system for incoming parcels.", llm_mode="live", research="off", innovation=False)
    d.until("gate3")
    d.step("gate3")
    assert d.wait() == "failed"
    run = d.c.get(f"/api/runs/{d.rid}").json()
    assert run["station"] == 24 and run["retry_eligible"] and "deadline" in run["error"]
    assert parts == expected_parts
    draft = d.state
    assert draft["brief"]["markdown"] and draft["baseline"] and draft["prd"] and draft["slices"]
    assert {key: draft[key] for key in keys} == artifacts[0]
    assert not draft["qa"]["handoff"] and not draft["qa"].get("verified_final")
    export = f"/api/projects/{d.pid}/export"
    request = {"what": "slices", "format": "json"}
    assert d.c.post(export, json=request).status_code == 409
    assert d.c.post(export, json={"what": "state", "format": "json"}).status_code == 409
    assert d.c.post(export, json={"format": "json"}).status_code == 409
    assert d.c.post(export, json={"what": "brief", "format": "json"}).status_code == 409
    assert d.c.post(export, json={"what": "prd", "format": "json"}).status_code == 409
    assert d.c.get(f"/api/runs/{d.rid}/state").json()["slices"] == draft["slices"]
    failures = [e for e in d.events if e["type"] == "station.failed" and e["station"] == 24]
    assert [e.get("retrying", False) for e in failures] == [True] * min(limit, 2) + [False]

    deadlines = False
    last_failed_event = failures[-1]["id"]
    assert d.c.post(f"/api/runs/{d.rid}/retry").status_code == 202
    d.until("gate4")
    resumed = d.state
    assert {key: resumed[key] for key in keys} == artifacts[0]
    assert all(snapshot == artifacts[0] for snapshot in artifacts)
    assert parts == [*expected_parts, "full"]
    assert rules.verified_handoff(resumed, 2)
    assert d.c.post(export, json={"what": "state", "format": "json"}).status_code == 409
    starts = [e for e in d.events if e["type"] == "station.started"]
    assert [e["station"] for e in starts if e["id"] > last_failed_event] == [24]
    assert sum(e["station"] == 24 for e in starts) == min(limit, 2) + 2
    d.until("completed")
    assert d.c.post(export, json=request).status_code == 200
    assert d.c.post(export, json={"what": "state", "format": "json"}).headers["X-Handoff-Status"] == "verified"


@pytest.mark.usefixtures("provider")
def test_priced_review_usage_survives_exhaustion_without_charging_twice(drive, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_retries", 1)
    adapter = sys.modules["litellm"]
    original = adapter.acompletion
    review_parts = []

    async def complete(**kwargs):
        if trace.get()["agent"] != "implementation_review":
            return await original(**kwargs)
        part = json.loads(kwargs["messages"][1]["content"].splitlines()[1]).get("review_part", "full")
        review_parts.append(part)
        if len(review_parts) == 1 or part == "backlog":
            raise GenerationDeadline()
        content = json.dumps({"comment": "Reviewed", "issues": [], "prd_issues": []})
        return SimpleNamespace(
            usage=SimpleNamespace(total_tokens=1000 if part == "prd" else 50),
            price=2.50 if part == "prd" else 0.75,
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        )

    monkeypatch.setattr(adapter, "acompletion", complete)
    monkeypatch.setattr(adapter, "completion_cost", lambda response: getattr(response, "price", 0))
    d = drive(text="Plan a dispatch system for incoming parcels.", llm_mode="live", research="off", innovation=False)
    d.until("gate3")
    d.step("gate3")
    assert d.wait() == "failed"
    exhausted_usage = d.state["meta"]["usage"]
    assert exhausted_usage["cost_usd"] == 2.50
    retry = f"/api/runs/{d.rid}/retry"
    monkeypatch.setitem(get_thresholds()["run"], "max_cost_usd", 2.50)
    assert d.c.post(retry).status_code == 202
    assert d.wait() == "failed"
    assert "cost limit" in d.c.get(f"/api/runs/{d.rid}").json()["error"]
    assert review_parts == ["full", "prd", "backlog"]
    assert d.state["meta"]["usage"] == exhausted_usage

    monkeypatch.setitem(get_thresholds()["run"], "max_cost_usd", 5.0)
    assert d.c.post(retry).status_code == 202
    d.until("completed")
    usage = d.state["meta"]["usage"]
    assert usage["tokens"] == exhausted_usage["tokens"] + 50
    assert usage["cost_usd"] == 3.25
    assert usage["unpriced_calls"] == exhausted_usage["unpriced_calls"]
    events = [e for e in d.events if e.get("station") == 24 and "tokens" in e]
    assert sum(e["tokens"] for e in events) == 1050
    assert sum(e["cost_usd"] for e in events) == 3.25
    assert review_parts == ["full", "prd", "backlog", "full"]


def test_pending_old_handoff_reconciles_only_uncheckpointed_event_usage(drive):
    d = drive(research="off")
    d.until("grill")
    with session() as db:
        for kind, tokens, cost, extra in (
            ("station.failed", 6, 0.06, {"retrying": True}),
            ("station.completed", 12, 0.12, {}),
            ("station.failed", 20, 0.20, {"retrying": True}),
            ("station.failed", 30, 0.30, {}),
            ("station.failed", 40, 0.40, {"retrying": True, "handoff_recovery": True}),
            ("station.failed", 50, 0.50, {"handoff_usage": {"tokens": 90, "cost_usd": 0.90, "unpriced_calls": 0}}),
        ):
            db.add(RunEvent(run_id=d.rid, type=kind, data={"station": 24, "tokens": tokens, "cost_usd": cost, **extra}))
    meta = {"usage": {"tokens": 18, "cost_usd": 0.18}}
    restore_handoff_usage(d.rid, meta)
    assert meta["usage"] == {"tokens": 158, "cost_usd": 1.58, "unpriced_calls": 0}
    restore_handoff_usage(d.rid, meta)
    assert meta["usage"] == {"tokens": 158, "cost_usd": 1.58, "unpriced_calls": 0}


def test_review_rejects_real_omissions_after_structural_coverage_passes(monkeypatch):
    from factory import gates, graph

    s = project()
    req = "Only a supervisor may release a locked package, after documenting the reason."
    s["requirements"] = [stations.requirement("release-rule", req, "approved_scope")]
    s["baseline"] = {"requirement_ids": ["release-rule"]}
    s["slices"] = [item("release", "release-rule", "Given a package, when released, then show success.", True)]
    s["prd"] = {"goals": ["All workers can release a package"]}

    def review(_, prompt, schema, inputs):
        assert prompt == "implementation_review"
        assert all(inputs["checks"].values())
        assert inputs["requirements"][0]["text"] == req
        return schema(
            comment="Record the release authority and supporting reason.",
            issues=["release / release-rule omits the denial case and documented reason"],
            prd_issues=["The release goal wrongly grants this ability to all workers"],
        )

    monkeypatch.setattr(stations, "ask", review)
    stations.s24_handoff_qa(s, None)
    assert not rules.backlog_exportable(s)
    assert s["qa"]["feedback"]["22"] and s["qa"]["feedback"]["23"]
    assert graph.after_handoff({"s": s}) == "retry_prd"
    with pytest.raises(gates.GateError):
        gates.validate("gate4", {"action": "approve", "override": True, "note": "Skip QA"}, s)


def test_wall_clock_deadline_cancels_provider_wait():
    import asyncio

    from factory.llm import GenerationDeadline, _complete_before_deadline

    finished = False

    async def slow():
        nonlocal finished
        try:
            await asyncio.Event().wait()
        finally:
            finished = True

    with pytest.raises(GenerationDeadline):
        asyncio.run(_complete_before_deadline(slow, 0.01))
    assert finished


def test_qualified_client_confirmation_preserves_custom_revision_and_evidence(monkeypatch):
    s = project()
    answer = "Yes, but after-hours reopening requires two supervisors."
    policy = "After-hours reopening requires two supervisors."
    r = stations.requirement("reopen", "A supervisor may reopen.", "proposed")
    s["requirements"] = [r]
    s["decisions"] = [{"id": "decision", "gap_ids": [], "requirement_id": r["id"], "title": "Reopening"}]
    s["questions"] = [
        {
            "id": "later-round",
            "decision_id": "decision",
            "requirement_id": r["id"],
            "text": "Is the reopening rule correct?",
            "options": ["Yes, that is right", "No, change it"],
        }
    ]
    s["client_rounds"] = [{"round": 1, "respondent": "Client", "questions": [], "answers": []}]
    s["pending_answers"] = {
        "respondent": "Client",
        "scope_changed": False,
        "idea_decisions": [],
        "answers": [{"question_id": "later-round", "answer": answer}],
    }

    def map_answer(_, prompt, schema, inputs):
        assert prompt == "answer_integrator"
        assert inputs["answers"][0]["prior_requirement"] == "A supervisor may reopen."
        return schema(mappings=[{"question_id": "later-round", "requirement": policy, "resolves": True}])

    monkeypatch.setattr(stations, "ask", map_answer)
    stations.s20_answer_integrator(s, None)
    assert r["status"] == "client_confirmed" and not r["has_authority"]
    assert r["text"] == policy and r["evidence"][0]["quote"] == answer
    assert rules.linked_client_answer(r, rules.client_answer_records(s))["round"] == 2
    assert rules.ungrounded(s) == []
