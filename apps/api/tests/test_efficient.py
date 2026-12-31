"""Offline provider responses exercise the live dispatch, schema validation and graph."""

import json
import sys
from types import SimpleNamespace as Obj

import pytest

from factory import llm, mock, rules, stations
from factory.settings import get_settings
from factory.state import new_state

from .conftest import Driver

AREAS = ["users", "core_input", "core_processing", "core_data_source", "core_output", "core_edge_cases"]
MODEL = "nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b"


@pytest.fixture
def provider(monkeypatch):
    cfg = get_settings()
    for tier in ("cheap", "mid", "strong"):
        monkeypatch.setattr(cfg, "model_" + tier, MODEL)
    monkeypatch.setattr(cfg, "efficient_planning", True)
    monkeypatch.setattr(cfg, "direct_single_gap", False)
    calls = []

    def completion(**kwargs):
        name = llm.trace.get()["agent"]
        messages = kwargs["messages"]
        data = json.loads(messages[1]["content"].splitlines()[1])
        calls.append((name, data, kwargs))
        if name in ("intake", "extractor", "intake_extract"):
            text = data["text"]
            out = {
                "language": "en",
                "category": "workflow",
                "confidence": 0.4,
                "project_type": "generic",
                "requirements": [{"text": text, "quote": text}],
                "glossary": [],
            }
        elif name == "gap_analyst":
            areas = AREAS if "dispatch" in data["text"] else AREAS[-1:]
            out = {
                "gaps": [
                    {
                        "area": a,
                        "title": a,
                        "kind": "missing",
                        "blocking": True,
                        "why": "Changes behavior",
                        "ask": f"What rule applies for {a}?",
                        "recommend": f"Use policy for {a}.",
                    }
                    for a in areas
                ]
            }
        elif name == "gap_choice":
            out = {"gap_id": data["gaps"][0]["id"]}
        elif name == "griller":
            out = {"question": None}
        elif name == "implementation_review":
            criteria = data["slices"][0]["acceptance"]
            issues = [] if any("unauthorized role" in c for c in criteria) else ["S0 must enforce the approved role"]
            out = {"issues": issues, "prd_issues": [], "comment": "Checked roles"}
        elif name == "slice_repair":
            out = {
                "slices": [
                    {
                        **data["existing_slices"][0],
                        "acceptance": ["Given an unauthorized role, when dispatch is attempted, then deny the action."],
                    }
                ]
            }
        else:
            out = mock.respond(name, data, False)
        return Obj(usage=Obj(total_tokens=10), choices=[Obj(message=Obj(content=json.dumps(out)))])

    async def acompletion(**kwargs):
        return completion(**kwargs)

    monkeypatch.setitem(
        sys.modules, "litellm", Obj(completion=completion, acompletion=acompletion, completion_cost=lambda **kw: 0)
    )
    return calls


def test_full_interview_and_semantic_retry(client, provider):
    d = Driver(
        client, text="Plan a dispatch system for incoming parcels.", llm_mode="live", research="off", innovation=False
    )
    d.until("completed")
    assert len(d.questions) == len(AREAS)
    assert len({q["gap_id"] for q in d.questions}) == len(AREAS)
    state = d.state
    assert rules.verified_handoff(state, 2)
    for q in d.questions:
        assert q["recommended"] in state["brief"]["markdown"]
    names = [c[0] for c in provider]
    assert names.count("intake_extract") == 1
    assert names.count("slicer") == names.count("slice_repair") == 1
    assert names.count("implementation_review") == 2
    for name, data, kwargs in provider:
        assert 0 < kwargs["timeout"].read <= 120
        if name == "gap_choice":
            assert kwargs["extra_body"]["chat_template_kwargs"]["enable_thinking"] is False
            assert data["history"][-1]["answer"]
        if name == "implementation_review":
            assert "extra_body" not in kwargs
            assert data["slices"][0]["acceptance"] and data["requirements"]
    repair = next(data for name, data, _ in provider if name == "slice_repair")
    assert "approved role" in str(repair["feedback"])
    assert state["slices"][0]["acceptance"][:-1] == repair["existing_slices"][0]["acceptance"]
    perf = client.get(f"/api/runs/{d.rid}").json()["performance"]
    assert perf["model_attempts"] == len(provider)
    assert perf["reported_tokens"] == 10 * len(provider)
    assert perf["within_target"] is True
    state["slices"][0]["acceptance"].clear()
    assert not rules.verified_handoff(state, 2)


def test_paired_source_and_answer_retention(provider):
    sources = [
        "Curators label exhibits",
        "Editors schedule articles",
        "Inspectors report defects",
        "Vendors reserve stalls",
        "Analysts reconcile invoices",
        "Drivers log mileage",
        "Members renew permits",
        "Technicians record readings",
        "Managers review leave",
        "Residents request repairs",
    ]
    totals = []
    for efficient in (False, True):
        provider.clear()
        for text in sources:
            s = new_state("Test", "Test", [{"id": "request", "text": text}], {}, "live")
            s["meta"]["efficient"] = efficient
            for stage in (1, 2, 3):
                stations.STATIONS[stage](s, None)
            assert s["requirements"][0]["evidence"][0]["quote"] == text
            q = stations.next_grill_question(s)
            assert q and q["gap_id"] == "G1"
            s["grill"]["current"] = q
            stations.apply_grill_answer(
                s, {"qid": "Q1", "action": "answer", "has_authority": True, "answer": "Retry after 45 seconds"}
            )
            assert stations.next_grill_question(s) is None
            stations.s5_integrator(s, None)
            assert "45 seconds" in s["requirements"][-1]["text"]
            assert s["gaps"][0]["resolved_by"] == "R2"
        totals.append((len(provider), sum(len(json.dumps(k["messages"]).encode()) for _, _, k in provider)))
    print("Paired interview calls and serialized message bytes", totals)
    assert [t[0] for t in totals] == [50, 20]
    assert totals[1][1] < totals[0][1]


def test_explicit_stop_leaves_remaining_decisions_open(provider):
    s = new_state("Test", "Test", [{"id": "request", "text": "Plan dispatch"}], {}, "live")
    for stage in (1, 2, 3):
        stations.STATIONS[stage](s, None)
    for n in range(5):
        q = stations.next_grill_question(s)
        assert q
        s["grill"]["current"] = q
        stations.apply_grill_answer(s, {"qid": q["qid"], "action": "stop" if n == 4 else "ask_client"})
    assert stations.next_grill_question(s) is None
    stations.s5_integrator(s, None)
    assert len(s["grill"]["log"]) == 4
    assert all(not g["resolved_by"] for g in s["gaps"])
    assert len(s["requirements"]) == 1


def test_incomplete_meter_cannot_pass_target():
    from factory.performance import performance

    run = Obj(
        options={"llm_mode": "live"},
        status="completed",
        machine_ms=280000,
        metered_responses=2,
        model_attempts=3,
        reported_tokens=30000,
    )
    assert performance(run)["within_target"] is None
    run.metered_responses = 3
    run.machine_ms = 300001
    assert performance(run)["within_target"] is False
    run.machine_ms = 200000
    run.reported_tokens = 40001
    assert performance(run)["within_target"] is False


def test_gap_choice_validation_fallback(provider, monkeypatch):
    s = new_state("Test", "Test", [{"id": "request", "text": "Plan dispatch"}], {}, "live")
    for stage in (1, 2, 3):
        stations.STATIONS[stage](s, None)
    # Tie the first two candidates so selection runs even before any answers.
    s["gaps"][0]["area"] = "scope"
    s["gaps"][1]["area"] = "users"
    replies = iter(["{}", "{}", '{"gap_id":"unknown"}', "{}", '{"gap_id":null}', "{}", '{"gap_id":"G5"}'])
    monkeypatch.setattr(llm, "_complete", lambda *args: next(replies))
    for gid in ("G1", "G2"):
        q = stations.next_grill_question(s)
        assert q and q["gap_id"] == gid
        s["grill"]["current"] = q
        stations.apply_grill_answer(s, {"qid": q["qid"], "action": "ask_client"})
    assert stations.next_grill_question(s) is None
    assert stations.next_grill_question(s)["gap_id"] == "G5"

    def unavailable(*args):
        raise llm.ServiceUnavailable("offline")

    monkeypatch.setattr(llm, "_complete", unavailable)
    with pytest.raises(llm.ServiceUnavailable):
        stations.next_grill_question(s)
