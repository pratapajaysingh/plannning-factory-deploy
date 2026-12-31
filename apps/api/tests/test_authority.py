import pytest

from factory import gates, rules, schemas, stations
from factory.state import new_state

STUDIO = (
    "Build a platform where independent musicians can book rehearsal studios, split booking costs "
    "among band members, manage equipment requirements and handle cancellations."
)


def draft(text):
    s = new_state("Example", "Client", [{"id": "request", "text": text}], {}, "mock")
    stations.s2_extractor(s, None)
    s["gaps"] = [
        schemas.Gap(
            id="G1",
            title="Allocation",
            kind="missing",
            why="No rule supplied",
            ask="How should allocations work?",
            recommend="Equal shares",
            blocking=True,
        ).model_dump()
    ]
    s["grill"]["current"] = dict(qid="Q1", gap_id="G1", text="How?", recommended="Equal shares")
    stations.apply_grill_answer(s, dict(action="answer", answer="Equal shares", has_authority=False))
    for step in (
        stations.s5_integrator,
        stations.s15_merger,
        stations.s16_question_strategist,
        stations.s17_writer,
        stations.s18_checker,
        stations.s19_verifier,
    ):
        step(s, None)
    return s


@pytest.mark.parametrize(
    "text",
    [
        STUDIO,
        "Allocate stock across warehouses.",
        "Assign coursework to groups.",
        "Distribute shipments across delivery routes.",
        "Allocate team expenses.",
    ],
)
def test_authority_lifecycle(text):
    s = draft(text)
    assert s["qa"]["passed"], s["qa"]["issues"]
    assert rules.blocking_gaps(s)
    assert "Proposals awaiting client confirmation" in s["brief"]["markdown"]
    assert "Confirmed by the project manager" not in s["brief"]["markdown"]
    gates.validate("gate2", {"action": "approve"}, s)
    with pytest.raises(gates.GateError):
        gates.validate("gate3", dict(action="client_approved", approver="A"), s)
    q = next(q for q in s["questions"] if q["gap_id"] == "G1")
    s["pending_answers"] = dict(
        respondent="A",
        scope_changed=False,
        idea_decisions=[],
        answers=[dict(question_id=q["id"], answer="Use weighted shares")],
    )
    stations.s20_answer_integrator(s, None)
    stations.s21_archivist(s, None)
    assert not rules.open_gaps(s)
    assert "Equal shares" not in s["brief"]["markdown"]
    assert "Use weighted shares" in s["brief"]["markdown"]
    assert rules.is_grounded(s, s["requirements"][-1])


def test_stale_and_forged_approval():
    s = draft(STUDIO)
    s["gaps"][0]["why"] = "Changed"
    with pytest.raises(gates.GateError):
        gates.validate("gate2", dict(action="approve"), s)
    r = s["requirements"][-1]
    r.update(status="internally_confirmed", has_authority=True)
    s["gaps"][0]["resolved_by"] = r["id"]
    assert rules.unlinked_internal(s) == [r["id"]]
    assert rules.decision_errors(s)
    stations.approve_baseline(s, dict(action="client_approved", approver="A"))
    assert r["id"] not in s["baseline"]["requirement_ids"]


def test_unsupported_research_is_blocked():
    s = draft(STUDIO)
    s["research"].update(route="research", synthesis={"summary": "All products lack this feature."})
    stations.s18_checker(s, None)
    assert not next(c for c in s["qa"]["checks"] if c["id"] == "evidence")["passed"]


def test_studio_mock_workflow(drive):
    d = drive(text=STUDIO, title="Practice", research="off")
    assert d.wait() == "grill"
    d.grill(lambda _: dict(action="answer", answer="Equal shares", has_authority=False))
    d.until("gate2")
    assert "Proposals awaiting client confirmation" in d.payload()["markdown"]
    assert not d.payload()["escalated"]
    d.until("client")
    packet = d.c.get(f"/api/client/{d.project['client_token']}").json()
    policy = "Independent musicians can edit equipment requirements."
    assert any("Which changes may" in q["text"] for q in packet["questions"])
    assert d.answer_client().status_code == 202
    d.until("client")
    packet = d.c.get(f"/api/client/{d.project['client_token']}").json()
    assert any("Which changes may" in q["text"] for q in packet["questions"])
    answers = [
        {
            "question_id": q["id"],
            "answer": policy if "Which changes may" in q["text"] else "Band members split costs equally.",
        }
        for q in packet["questions"]
    ]
    assert d.answer_client(answers=answers).status_code == 202
    d.until("completed")
    assert d.state["qa"]["passed"]
    assert all(check["passed"] for check in d.state["qa"]["handoff"])
    assert any("edit the equipment requirement" in case for issue in d.state["slices"] for case in issue["acceptance"])


def test_duplicate_mappings_keep_gap_open(monkeypatch):
    s = draft(STUDIO)
    q = next(q for q in s["questions"] if q["gap_id"] == "G1")
    s["pending_answers"] = dict(
        respondent="A",
        scope_changed=False,
        idea_decisions=[],
        answers=[dict(question_id=q["id"], answer="Only for the deposit")],
    )
    mappings = [
        schemas.AnswerMapping(question_id=q["id"], requirement=value, resolves=True)
        for value in ("Every charge", "Only the deposit")
    ]
    monkeypatch.setattr(stations, "ask", lambda *_: schemas.AnswerOut(mappings=mappings, scope_changed=False))
    stations.s20_answer_integrator(s, None)
    assert rules.blocking_gaps(s)
    assert s["requirements"][-1]["status"] == "proposed"


def test_repeated_findings_stop_and_preserve_diagnostics(monkeypatch):
    s = draft(STUDIO)
    finding = schemas.QaIssue(step=17, message="Unsupported rule in summary")
    monkeypatch.setattr(stations, "ask", lambda *_: schemas.VerifyOut(passed=False, issues=[finding]))
    stations.s19_verifier(s, None)
    assert not s["qa"]["stalled"]
    stations.s19_verifier(s, None)
    assert s["qa"]["stalled"]
    assert s["qa"]["repair_history"][-1]["dependency"] == "review"
    with pytest.raises(gates.GateError):
        gates.validate("gate2", dict(action="approve", override=True, approver="A", note="Ignore"), s)
