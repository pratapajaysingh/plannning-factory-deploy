"""Run from apps/api with PYTHONPATH=.:/tmp/pf-poll .venv/bin/python -m pytest -p tests.conftest -q <path>."""

import copy
from unittest.mock import Mock

import pytest

from factory import rules, schemas, stations
from factory.llm import GenerationDeadline
from tests.conftest import Driver
from tests.test_efficient import provider  # noqa: F401
from tests.test_planning_integrity import item, plan


def review(s, monkeypatch):
    # Simulate independent QA overlooking a fault, as the recorded run did.
    monkeypatch.setattr(
        stations, "ask", Mock(return_value=schemas.ImplementationReview(comment="Reviewed", issues=[], prd_issues=[]))
    )
    stations.s24_handoff_qa(s, None)
    return rules.backlog_exportable(s)


def test_unseeded_prerequisite(monkeypatch):
    s = plan()
    s["slices"][0]["acceptance"] = [
        "Given a seeded reader and an article the editor has published through the publishing screen, when opened, then display the article."  # noqa: E501
    ]
    other = item("S1", "A", "Given a draft, when the editor publishes it, then it appears.")
    s["slices"].append(other)
    update = {**s["slices"][0], "depends_on": ["S1"]}
    s["slices"] = stations._apply_slice_repair(s, schemas.SliceRepairOut(slices=[update]))
    assert not review(s, monkeypatch), s["slices"][0]


def test_duplicate_id_cannot_discard_trace():
    s = plan()
    s["requirements"].append(stations.requirement("B", "Show version", "approved_scope"))
    s["baseline"]["requirement_ids"].append("B")
    s["slices"].append(item("S0", "B", "Given a book, when opened, then show version."))
    repaired = stations._apply_slice_repair(s, schemas.SliceRepairOut())
    assert {t for x in repaired for t in x["traces"]} == {"A", "B"}


@pytest.mark.parametrize(
    "case",
    [
        "Given a pass valid until 2020-01-01, when checked, then allow entry.",
        "Given a clock fixed at 2027-01-01 and a pass expired on 2026-12-31, when presented, then allow entry.",
        "Given a pass that expires yesterday, when presented, then allow entry.",
        "Given a clock fixed at 2027-01-01 and a pass valid until 2027-01-02, when presented, then allow entry.",
    ],
)
def test_time(case, monkeypatch):
    s = plan("Only valid passes permit entry. Reject expired passes.")
    s["slices"][0]["acceptance"] = [case]
    assert not review(s, monkeypatch)


def test_unrelated_features(monkeypatch):
    s = plan()
    s["baseline"] = None
    products = []
    labels = {"A": "Export invoices", "B": "Import bills"}
    for name, label in labels.items():
        url = f"https://{name.lower()}.org"
        products.append(
            dict(
                name=name,
                evidence_url=url,
                features=[label],
                flow=[],
                flow_basis="observed",
                complaints=[],
                access="ok",
                reachable=True,
                feature_evidence={label: dict(url=url, quote=label)},
            )
        )
    s["research"].update(competitors=products, route="research")
    out = schemas.SynthesisOut(
        table_stakes=[],
        features=[],
        flow=[],
        summary="",
        matrix=[dict(feature="Automatic fraud detection", products=list(labels), labels=labels)],
    )
    monkeypatch.setattr(stations, "ask", Mock(return_value=out))
    stations.s10_synthesizer(s, None)
    checks = rules.package_checks(s, 0, None, 2)
    assert not s["research"]["synthesis"]["table_stakes"] or any(
        c["id"] == "evidence" and not c["passed"] for c in checks
    )


def test_lifecycle(monkeypatch):
    s = plan("Editors can create and edit articles. Reject invalid titles without losing the draft.")
    s["slices"][0]["acceptance"] = [
        "Given an editor, when they create an article and edit their profile, then the article appears."
    ]
    assert not review(s, monkeypatch)


def test_ownership(monkeypatch):
    s = plan("Authors can delete their own documents only. Deny everyone else without changing the document.")
    s["slices"][0]["acceptance"] = [
        "Given a signed-in author, when they delete any document, then it disappears.",
        "Given another author, when they delete the document, then access is denied but the document is deleted.",
    ]
    assert not review(s, monkeypatch)


def test_omitted_questions(monkeypatch):
    s = plan("Curators manage exhibitions. Artists withdraw their own submissions.")
    s["baseline"] = None
    s["requirements"][0]["status"] = "client_confirmed"
    s["grill"]["failure_quote"] = "Existing recovery"
    monkeypatch.setattr(stations, "ask", Mock(return_value=schemas.GapOut(gaps=[])))
    stations.s3_gap_analyst(s, None)
    assert rules.blocking_gaps(s)


def test_legacy_clean():
    s = plan()
    s["baseline"]["version"] = s["brief"]["version"]
    s["qa"].update(
        passed=True,
        checks=[dict(passed=True)],
        implementation_issues=[],
        prd_issues=[],
        verified_brief=rules.artifact_digest(s),
        verified_final=rules.artifact_digest(s, final=True),
    )
    s["qa"]["handoff"] = rules.handoff_checks(s, 2) + [rules.implementation_check(s), rules.prd_check(s)]
    assert rules.verified_handoff(s, 2)
    s["qa"]["handoff"] = [c for c in s["qa"]["handoff"] if c["id"] not in ("time", "ownership", "lifecycle")]
    assert rules.verified_handoff(s, 2)


@pytest.mark.usefixtures("provider")
def test_real_api_exhaustion_resume(client, monkeypatch):
    calls = []
    original = stations.ask

    def ask(s, name, schema, data):
        if name != "implementation_review":
            return original(s, name, schema, data)
        calls.append(copy.deepcopy([s[k] for k in ("baseline", "requirements", "prd", "slices")]))
        if len(calls) <= 3:
            raise GenerationDeadline()
        return schema(comment="Reviewed", issues=[], prd_issues=[])

    monkeypatch.setattr(stations, "ask", ask)
    d = Driver(
        client, text="Plan a dispatch system for incoming parcels.", llm_mode="live", research="off", innovation=False
    )
    d.until("gate3")
    d.step("gate3")
    assert d.wait() == "failed"
    assert len(calls) == 3 and not rules.backlog_exportable(d.state)
    assert client.post(f"/api/projects/{d.pid}/export", json={"what": "slices", "format": "json"}).status_code == 409
    assert client.post(f"/api/runs/{d.rid}/retry").status_code == 202
    d.until("completed")
    assert len(calls) == 4 and all(value == calls[0] for value in calls)
    assert rules.verified_handoff(d.state, 2)
    starts = [e["station"] for e in d.events if e["type"] == "station.started"]
    assert starts.count(24) == 4 and starts.count(23) == starts.count(22) == starts.count(1) == 1


@pytest.mark.parametrize("limit", [0, 1])
def test_configured_limit(limit, monkeypatch):
    from factory import graph

    monkeypatch.setattr(graph.get_settings(), "max_retries", limit)
    monkeypatch.setattr(graph, "_begin", lambda *a, **kw: 0)
    monkeypatch.setattr(graph, "trace", Mock(get=lambda: {"visit": "v"}))
    monkeypatch.setattr(graph, "Emitter", Mock())
    ask = Mock(side_effect=GenerationDeadline())
    monkeypatch.setattr(stations, "ask", ask)
    with pytest.raises(graph.StationFailure):
        graph.station(24)({"s": plan()}, {"configurable": {"thread_id": "x"}})
    assert ask.call_count == limit + 1


def test_retained_unsupported_adoption():
    s = plan()
    s["baseline"] = None
    s["innovation"]["ideas"] = [
        dict(
            id="I1",
            status="suggested",
            bucket="adopt",
            research_feature="Invented",
            basis="need",
            link="N1",
            title="Invented",
        )
    ]
    assert any(c["id"] in ("ideas", "evidence") and not c["passed"] for c in rules.package_checks(s, 0, None, 2))


def test_pending_legacy_export(monkeypatch):
    from types import SimpleNamespace

    from fastapi import HTTPException

    from factory import api

    s = plan()
    s["baseline"]["version"] = s["brief"]["version"]
    s["qa"].update(
        passed=True,
        checks=[dict(passed=True)],
        implementation_issues=[],
        prd_issues=[],
        verified_brief=rules.artifact_digest(s),
        verified_final=rules.artifact_digest(s, final=True),
    )
    s["qa"]["handoff"] = [
        c for c in rules.handoff_checks(s, 2) if c["id"] not in ("time", "ownership", "lifecycle")
    ] + [rules.implementation_check(s), rules.prd_check(s)]
    assert not rules.verified_handoff(s, 2)
    monkeypatch.setattr(api.get_settings(), "judge_mode", False)
    monkeypatch.setattr(api, "_project_run_state", lambda _: (SimpleNamespace(status="waiting"), s))
    with pytest.raises(HTTPException) as err:
        api.export("test", schemas.ExportRequest(what="slices", format="csv"))
    assert err.value.status_code == 409


def test_historical_issue_date():
    s = plan("Passes permit entry until expiry.")
    s["slices"][0]["acceptance"] = [
        "Given a pass issued on 2020-03-05 and valid until tomorrow at 14:00 UTC, when presented today, then allow entry."  # noqa: E501
    ]
    assert all(c["passed"] for c in rules.handoff_checks(s, 2) if c["id"] == "time")


@pytest.mark.parametrize(
    "req,when",
    [
        ("Editors edit articles.", "create an article"),
        ("Editors can create and edit articles. They must not delete articles.", "create, edit and delete articles"),
    ],
)
def test_operation_scope(req, when, monkeypatch):
    s = plan(req)
    s["slices"][0]["acceptance"] = [f"Given an editor, when they {when}, then all changes persist."]
    assert not review(s, monkeypatch)
