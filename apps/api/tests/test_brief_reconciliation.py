"""Isolated brief reconciliation, including a copied synthetic SQLite snapshot."""

import json
import sqlite3
from copy import deepcopy
from unittest.mock import Mock

import pytest

from factory import acceptance, gates, graph, rules, schemas, stations
from factory.state import new_state


def packet():
    state = new_state("Archive", "Owner", [{"id": "request", "text": "Archive records."}], {}, "live")
    state["meta"]["efficient"] = True
    state["grill"]["failure_quote"] = "Previously reviewed"
    state["gaps"] = [
        schemas.Gap(
            id="G1",
            area="core_access",
            title="Archive policy",
            kind="ambiguous",
            ask="Who can remove a record and how is access verified?",
            why="Access is restricted",
            recommend="Any member",
            blocking=True,
            ask_client=True,
        ).model_dump()
    ]
    state["requirements"] = [
        stations.requirement("R1", "Any member", "proposed", from_gap="G1", grill_ref="Q1", area="core_access")
    ]
    state["decisions"] = [
        schemas.Decision(id="D1", title="Archive policy", requirement_id="R1", gap_ids=["G1"]).model_dump()
    ]
    stations.s16_question_strategist(state, None)
    return state


def submit(s, monkeypatch, answer, resolves=True):
    qid = s["questions"][0]["id"]
    payload = gates.validate(
        "client", dict(round=1, respondent="Owner", answers=[dict(question_id=qid, answer=answer)]), s
    )
    graph._apply_client(s, payload, None)

    def provider(_, name, schema, inputs):
        assert name == "answer_integrator"
        assert inputs["answers"][0]["prior_requirement"] is None
        return schema(mappings=[dict(question_id=qid, requirement="Any member", resolves=resolves)])

    monkeypatch.setattr(stations, "ask", provider)
    stations.s20_answer_integrator(s, None)


def test_client_correction_wins_and_links_are_restored_on_a_database_copy(tmp_path, monkeypatch):
    s = packet()
    answer = "Only archivists with matching credentials may remove records. Deny all other requests."
    submit(s, monkeypatch, answer)
    assert s["requirements"][0]["text"] == answer
    assert not s["questions"] and not s["decisions"] and not rules.decision_errors(s)
    s["gaps"][0].update(resolved_by=None, ask_client=True)
    s["requirements"][0].update(status="proposed", text="Any member", evidence=[])
    s["requirements"].append(
        stations.requirement("R2", "Guests may remove records", "proposed", from_gap="G1", grill_ref="Q2")
    )
    with sqlite3.connect(tmp_path / "fixture.db") as original, sqlite3.connect(tmp_path / "copy.db") as db:
        original.execute("CREATE TABLE state_snapshots (state TEXT)")
        original.execute("INSERT INTO state_snapshots VALUES (?)", (json.dumps(s),))
        original.commit()
        original.backup(db)
        replay = json.loads(db.execute("SELECT state FROM state_snapshots").fetchone()[0])
        duplicate = {**replay["gaps"][0], "title": "Renamed", "requirement_ids": ["R1"]}
        monkeypatch.setattr(stations, "ask", Mock(return_value=schemas.GapOut(gaps=[duplicate])))
        stations.s3_gap_analyst(replay, None)
        stations.s15_merger(replay, None)
        stations.s16_question_strategist(replay, None)
        assert not rules.open_gaps(replay) and not replay["questions"] and not replay["decisions"]
        assert not rules.decision_errors(replay) and not rules.ungrounded(replay)
        assert replay["requirements"][0]["text"] == answer
        assert replay["requirements"][0]["status"] == "client_confirmed"
        assert len(replay["requirements"]) == 1
        d = replay["client_rounds"][0]["questions"][0]["decision"]
        assert d["requirement_id"] == replay["gaps"][0]["resolved_by"] == "R1"
        assert d["superseded_proposals"][0]["id"] == "R2"

        def review(_, name, schema, inputs):
            if name == "writer":
                return schema(summary="Archive access", goal="Protect stored records.")
            assert name == "verifier"
            assert inputs["requirements"][0]["authority_basis"] == "client_answer"
            assert inputs["requirements"][0]["text"] == answer
            return schema(passed=True, issues=[])

        monkeypatch.setattr(stations, "ask", review)
        stations.s17_writer(replay, None)
        stations.s18_checker(replay, None)
        stations.s19_verifier(replay, None)
        gates.validate("gate2", {"action": "approve"}, replay)
        replay["requirements"][0]["evidence"] = []
        with pytest.raises(gates.GateError):
            gates.validate("gate2", {"action": "approve"}, replay)
        assert json.loads(original.execute("SELECT state FROM state_snapshots").fetchone()[0]) == s


def test_partial_response_is_not_authorization(monkeypatch):
    s = packet()
    submit(s, monkeypatch, "Archivists, but the proof is undecided.", resolves=False)
    monkeypatch.setattr(stations, "ask", Mock(return_value=schemas.MergeOut(decisions=[])))
    stations.s15_merger(s, None)
    stations.s16_question_strategist(s, None)
    assert len(rules.blocking_gaps(s)) == len(s["questions"]) == 1
    assert s["requirements"][0]["status"] == "proposed"
    assert "proof is undecided" in s["questions"][0]["text"]
    assert not rules.decision_errors(s)


def test_no_repair_without_matching_source(monkeypatch):
    s = packet()
    submit(s, monkeypatch, "Only the owner with a key.")
    s["source"]["documents"].pop()
    s["gaps"][0]["resolved_by"] = None
    s["requirements"][0].update(status="proposed", evidence=[])
    before = deepcopy(s["requirements"])
    stations._reconcile_client_answers(s)
    assert s["requirements"] == before and rules.blocking_gaps(s)
    assert rules.decision_errors(s)


@pytest.mark.parametrize(
    "text",
    [
        "Build a minimum management tool.",
        "Who supply manage documents.",
        "After managing invoices.",
        "All manage workspaces.",
        "Supervisors assign reviewer permission to edit documents.",
    ],
)
def test_fragments_do_not_become_roles(text):
    assert not acceptance.unresolved_decisions([dict(id="R", text=text)], [])


def test_distinct_actors_must_match_their_own_evidence():
    text = "Finance managers manage invoices. Authors edit their own drafts."
    req = dict(id="R", text=text, evidence=[dict(quote=text)])
    lifecycle, access = acceptance.unresolved_decisions([req], [])
    assert "finance manager" in lifecycle["ask"] and "invoice" in lifecycle["ask"]
    assert "author" in access["ask"] and "draft" in access["ask"]
    assert not acceptance.unresolved_decisions([{**req, "text": "Visitors manage invoices."}], [])
    assert acceptance.unresolved_decisions([req], [lifecycle]) == [access]


def test_saved_malformed_template_keeps_the_blocker_without_the_fragment():
    s = packet()
    gap = s["gaps"][0]
    gap.update(
        requirement_ids=["R1"],
        ask="How does after prove control of record, and what happens "
        "when proof is missing or belongs to another actor?",
    )
    stations._refresh_clarifications(s)
    assert rules.blocking_gaps(s) == [gap]
    assert "does after" not in gap["ask"] and "R1" in gap["ask"]


def test_exact_client_evidence_beats_a_stale_proposal_pointer(monkeypatch):
    s = packet()
    submit(s, monkeypatch, "Only authorized staff with verified badges.")
    confirmed = deepcopy(s["requirements"][0])
    confirmed["id"] = "R3"
    s["requirements"][0].update(status="proposed", text="Any member", evidence=[])
    s["requirements"].append(confirmed)
    s["gaps"][0]["resolved_by"] = None
    stations.s15_merger(s, None)
    q = s["client_rounds"][0]["questions"][0]
    assert q["decision"]["requirement_id"] == q["requirement_id"] == s["gaps"][0]["resolved_by"] == "R3"
    assert s["requirements"] == [confirmed]
    assert not rules.decision_errors(s) and not rules.ungrounded(s)
