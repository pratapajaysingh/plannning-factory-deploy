"""Offline regressions for the live planning path."""

import copy
from unittest.mock import Mock

import pytest

from factory import graph, rules, schemas, stations
from factory.llm import GenerationDeadline
from tests.conftest import Driver
from tests.test_efficient import provider  # noqa: F401
from tests.test_evidence_improvements import project
from tests.test_handoff_recovery import item


def plan(text="Readers see articles."):
    s = project(text)
    s["requirements"] = [stations.requirement("A", text, "approved_scope")]
    s["baseline"] = {"requirement_ids": ["A"]}
    s["prd"] = {"goals": [text]}
    s["slices"] = [item("S0", "A", "Given a seeded article, when opened, then show its title.", True)]
    return s


def failures(s):
    return {c["id"]: c["detail"] for c in rules.handoff_checks(s, 2) if not c["passed"]}


@pytest.mark.parametrize("exhaust", [True, False])
def test_local_deadline_recovery(monkeypatch, exhaust):
    s = plan()
    s["qa"]["feedback"] = {"23": ["Previous repair"]}
    before = copy.deepcopy(s)
    calls = []

    def ask(state, name, schema, data):
        calls.append(data.get("review_part", "full"))
        state["meta"]["usage"]["tokens"] += 1
        if len(calls) in (1, 3) or exhaust and len(calls) == 4:
            raise GenerationDeadline()
        return schema(comment="Reviewed", issues=[], prd_issues=["Extra goal"] if len(calls) == 2 else [])

    monkeypatch.setattr(stations, "ask", ask)
    monkeypatch.setattr(graph, "_begin", lambda *_a, **_kw: 0)
    monkeypatch.setattr(graph, "_finish", Mock())
    monkeypatch.setattr(graph, "Emitter", Mock())
    monkeypatch.setattr(graph, "trace", Mock(get=lambda: {"visit": "1"}))

    def run():
        return graph.station(24)({"s": s}, {"configurable": {"thread_id": "run"}})["s"]

    if exhaust:
        with pytest.raises(graph.StationFailure, match="deadline") as caught:
            run()
        assert caught.value.attempt["partial_issues"] == [{"step": 22, "message": "Extra goal"}]
    else:
        result = run()
        assert result["qa"]["prd_issues"] == ["Extra goal"]
        assert result["meta"]["usage"]["tokens"] == 4
        assert not rules.backlog_exportable(result)
    assert calls == ["full", "prd", "backlog", "backlog"]
    assert s == before


def test_repair_order_fixture_and_cycle(monkeypatch):
    s = plan()
    first = s["slices"][0]
    first["acceptance"] = ["Given an editor has published an article, when opened, then show the title."]
    later = item("S1", "A", "Given a draft, when published, then it is visible.")
    s["slices"] = [later, first]
    first["depends_on"] = ["S1"]
    assert "fixture" in failures(s)["tracer"]
    s["qa"]["feedback"] = {"23": ["Make S0 depend on S1"]}
    fixed = plan()["slices"][0]
    repair = Mock(return_value=schemas.SliceRepairOut(slices=[fixed], remove_acceptance={"S0": first["acceptance"]}))
    monkeypatch.setattr(stations, "ask", repair)
    stations.s23_slicer(s, None)
    assert not failures(s)
    assert s["slices"] == [fixed, later]
    assert repair.call_args.args[3]["tracer_contract"]["depends_on"] == []
    later["depends_on"] = ["S0"]
    s["slices"][0]["depends_on"] = ["S1"]
    assert {"dag", "tracer"} <= failures(s).keys()


@pytest.mark.parametrize(
    "given,bad",
    [
        ("a permit valid until 2020-01-12", True),
        ("a clock fixed at 2020-01-01 and permit valid until 2020-01-12", False),
        ("a clock fixed at 2020-02-01 and permit valid until 2020-01-12", True),
        ("an expired permit dated tomorrow", True),
        ("a permit valid until tomorrow", False),
    ],
)
def test_temporal(given, bad):
    s = plan("Use a permit before it expires.")
    s["slices"][0]["acceptance"] = [f"Given {given}, when presented, then allow entry."]
    assert ("time" in failures(s)) == bad


def test_behavior_is_more_than_a_trace():
    s = plan("Authors create, edit and delete their own manuscripts.")
    cases = s["slices"][0]["acceptance"]
    cases[:] = ["Given an author, when they create a manuscript, then it appears."]
    assert {"lifecycle", "ownership"} <= failures(s).keys()
    cases.extend(
        [
            "Given the verified author, when they edit their own manuscript, then the new title persists.",
            "Given the verified author, when they delete their own manuscript, then it disappears.",
        ]
    )
    assert failures(s).keys() == {"ownership"}
    cases.append("Given another author, when they delete the manuscript, then access is denied and it stays unchanged.")
    cases.append("Given another author, when they edit the manuscript, then access is denied and it stays unchanged.")
    assert not failures(s)


def test_semantic_sources(monkeypatch):
    s = project()
    products = []
    for n, label in [("Alpha", "Export invoices"), ("Beta", "Download bills"), ("Gamma", "Import bills")]:
        url = f"https://{n.lower()}.org"
        products.append(
            dict(
                name=n,
                evidence_url=url,
                features=[label],
                flow=[],
                flow_basis="observed",
                complaints=[],
                access="ok",
                reachable=True,
                feature_evidence={label: dict(url=url, quote=f"{label} as PDF.")},
            )
        )
    s["research"].update(competitors=products, route="research")
    out = schemas.SynthesisOut(
        table_stakes=[],
        features=[],
        flow=[],
        summary="",
        matrix=[
            dict(
                feature="Invoice export",
                products=["Alpha", "Beta", "Gamma"],
                labels={"Alpha": "Export invoices", "Beta": "Download bills", "Gamma": "Missing"},
            )
        ],
    )
    monkeypatch.setattr(stations, "ask", Mock(return_value=out))
    stations.s10_synthesizer(s, None)
    syn = s["research"]["synthesis"]
    assert syn["table_stakes"] == ["Invoice export"]
    assert len(syn["shared_evidence"]["Invoice export"]) == 2
    assert all(c["passed"] for c in rules.package_checks(s, 0, None, 2) if c["id"] == "evidence")
    syn["shared_evidence"]["Invoice export"][0]["url"] = "https://forged.org"
    assert "evidence" in {c["id"] for c in rules.package_checks(s, 0, None, 2) if not c["passed"]}
    products[1]["feature_evidence"]["Download bills"]["quote"] = "Not supported"
    stations.s10_synthesizer(s, None)
    assert not s["research"]["synthesis"]["table_stakes"]


def test_client_decides_lifecycle_and_access(monkeypatch):
    text = "Curators manage exhibitions. Artists withdraw their own submissions."
    s = project(text)
    s["meta"]["efficient"] = True
    s["requirements"] = [stations.requirement("R1", text, "client_confirmed", evidence=[dict(quote=text)])]
    s["grill"]["failure_quote"] = "Existing recovery"
    requests = {
        "core_access": "How does the artist prove control, and what happens if that fails?",
        "core_lifecycle": "Which exhibition changes may curators make after creation?",
    }

    def ask(_, name, schema, data):
        if name == "gap_analyst":
            assert data["decision_hints"] == {"access": ["R1"], "lifecycle": ["R1"]}
            return schema(
                gaps=[
                    dict(
                        area=k,
                        title=k,
                        ask=q,
                        why="Changes permissions",
                        recommend="Proposed policy",
                        kind="missing",
                        requirement_ids=["R1"],
                    )
                    for k, q in requests.items()
                ]
            )
        if name == "merger":
            return schema(decisions=[])
        assert name == "answer_integrator"
        return schema(
            mappings=[
                dict(question_id=a["question_id"], requirement=a["answer"], resolves=a["answer"] != "Undecided")
                for a in data["answers"]
            ]
        )

    monkeypatch.setattr(stations, "ask", ask)
    stations.s3_gap_analyst(s, None)
    assert len(rules.blocking_gaps(s)) == 2
    g = s["gaps"][0]
    s["grill"]["current"] = dict(qid="Q1", gap_id=g["id"], text=g["ask"], recommended=g["recommend"])
    stations.apply_grill_answer(s, dict(action="answer", answer="Anyone can withdraw", has_authority=False))
    stations.s5_integrator(s, None)
    assert s["requirements"][-1]["status"] == "proposed" and len(rules.blocking_gaps(s)) == 2
    for answers in [
        ["Artists must present a matching receipt or withdrawal is denied.", "Undecided"],
        ["Curators may create and edit exhibitions. Removal is prohibited."],
    ]:
        stations.s15_merger(s, None)
        stations.s16_question_strategist(s, None)
        assert [q["text"] for q in s["questions"]] == list(requests.values())[-len(answers) :]
        s["pending_answers"] = dict(
            respondent="Client",
            scope_changed=False,
            idea_decisions=[],
            answers=[dict(question_id=q["id"], answer=a) for q, a in zip(s["questions"], answers, strict=True)],
        )
        stations.s20_answer_integrator(s, None)
        assert not rules.approved_ids(s)
        assert len(rules.blocking_gaps(s)) == len(answers) - 1
    stations.approve_baseline(s, dict(approver="Client", action="client_approved"))
    approved = stations.baseline_items(s)
    assert len(approved) == 3
    assert all(rules.is_grounded(s, r) for r in approved)
    assert all(x not in str(approved) for x in ["Proposed policy", "Anyone can withdraw", "Undecided"])


def test_repeated_repairs_are_reviewed(monkeypatch):
    s = plan("Staff manage deliveries.")
    first = s["slices"][0]
    first["acceptance"] = ["Given staff, when staff enter details and save, then a delivery appears."]
    assert "lifecycle" in failures(s)
    s["slices"].append(item("S1", "A", "Given data, when saved, then it persists."))
    added = "Given a seeded delivery, when staff edit it, then the new destination persists."
    filtered = "Given a seeded delivery, when staff filter pending deliveries, then only pending deliveries appear."
    reply = Mock(
        side_effect=[
            schemas.SliceRepairOut(slices=[{"id": "S0", "acceptance": [added]}]),
            schemas.ImplementationReview(comment="Missing filter", issues=["S0 show a pending filter"], prd_issues=[]),
            schemas.SliceRepairOut(slices=[{"id": "S0", "acceptance": [filtered]}]),
            schemas.ImplementationReview(comment="Ready", issues=[], prd_issues=[]),
        ]
    )
    monkeypatch.setattr(stations, "ask", reply)
    for _ in range(2):
        stations.s24_handoff_qa(s, None)
        assert not rules.backlog_exportable(s)
        stations.s23_slicer(s, None)
        assert not rules.backlog_exportable(s)
        assert s["qa"]["last_handoff_findings"]
    assert added in s["slices"][0]["acceptance"]
    stations.s24_handoff_qa(s, None)
    assert rules.backlog_exportable(s)
    assert [call.args[1] for call in reply.call_args_list] == [
        "slice_repair",
        "implementation_review",
        "slice_repair",
        "implementation_review",
    ]
    s["slices"][0]["acceptance"].remove(added)
    assert not rules.backlog_exportable(s)


def test_shared_behavior_is_not_differentiation(monkeypatch):
    s = project()
    s["requirements"] = [stations.requirement("R1", "Share notes", "client_confirmed")]
    s["research"]["competitors"] = [dict(name="A", features=["Public links"], palette=[])]
    idea = dict(
        title="Public links",
        description="Share read-only notes",
        bucket="differentiate",
        basis="hypothesis",
        requirement_id="R1",
        job_help="Share notes",
    )
    monkeypatch.setattr(stations, "ask", Mock(return_value=schemas.IdeateOut(ideas=[idea], design_directions=[])))
    stations.s12_ideator(s, None)
    assert not s["innovation"]["ideas"]


@pytest.mark.usefixtures("provider")
def test_two_consecutive_timeouts_do_not_replay_the_pipeline(client, monkeypatch):
    calls = []
    original = stations.ask

    def review(s, name, schema, data):
        if name != "implementation_review":
            return original(s, name, schema, data)
        calls.append(data.get("review_part", "full"))
        if len(calls) <= 2:
            raise GenerationDeadline()
        assert data["requirements"]
        assert ("prd" in data) != ("slices" in data)
        return schema(comment="Reviewed", issues=[], prd_issues=[])

    monkeypatch.setattr(stations, "ask", review)
    d = Driver(
        client, text="Plan a dispatch system for incoming parcels.", llm_mode="live", research="off", innovation=False
    )
    d.until("completed")
    assert calls == ["full", "prd", "prd", "backlog"]
    starts = [e["station"] for e in d.events if e["type"] == "station.started"]
    assert starts.count(24) == 3 and starts.count(23) == starts.count(22) == starts.count(1) == 1
    assert rules.verified_handoff(d.state, 2)


def test_expiry_denial_and_future_success_are_separate():
    s = plan("Validate passes.")
    s["slices"][0]["acceptance"] = [
        "Given a clock fixed at 2027-01-01 and a pass valid until 2027-01-02, when presented, then allow entry.",
        "Given a clock fixed at 2027-01-01 and a pass expired on 2026-12-31, when presented, then deny entry.",
    ]
    assert not failures(s)
    s["slices"][0]["acceptance"][1] = s["slices"][0]["acceptance"][1].replace("2026-12-31", "2027-01-02")
    assert "time" in failures(s)


def test_contradictory_edge_on_seeded_tracer_keeps_independent_path(monkeypatch):
    s = plan()
    s["slices"].append(item("S1", "A", "Given a draft, when submitted, then show it."))
    s["qa"]["feedback"] = {"23": ["Depend on S1 for sample data"]}
    reply = Mock(
        side_effect=[
            schemas.SliceRepairOut(slices=[{**s["slices"][0], "depends_on": ["S1"]}]),
            schemas.ImplementationReview(comment="Reject", issues=["Missing approved filter"], prd_issues=[]),
        ]
    )
    monkeypatch.setattr(stations, "ask", reply)
    stations.s23_slicer(s, None)
    assert not s["slices"][0]["depends_on"]
    stations.s24_handoff_qa(s, None)
    assert not rules.backlog_exportable(s)
    assert "Missing approved filter" in str(s["qa"]["feedback"])
