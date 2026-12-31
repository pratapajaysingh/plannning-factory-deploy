import copy
from unittest.mock import Mock

import pytest

from factory import graph, llm, rules, schemas, stations
from factory.settings import get_settings
from factory.state import new_state


@pytest.mark.parametrize("recover", [True, False])
@pytest.mark.parametrize("missing_choices", [True, False])
def test_sanitizer_restarts_only_its_structured_request(monkeypatch, recover, missing_choices):
    s = new_state(
        "Private Project",
        "Acme Internal",
        [{"id": "source", "text": "Editors compare drafts and publish revisions."}],
        {},
        "live",
    )
    s["brief"]["goal"] = "Editors compare drafts and publish revisions"
    s["research"]["route"] = "research"
    s["requirements"] = [stations.requirement("drafts", "Editors compare drafts", "client_confirmed")]
    before = copy.deepcopy(s)
    calls = []
    replies = iter(
        [
            "{}",
            "{}",
            "invalid JSON",
            '{"queries":["Acme Internal editors compare drafts alex@example.com"]}' if recover else "{}",
        ]
    )

    def complete(_model, messages, usage):
        calls.append(copy.deepcopy(messages))
        usage["tokens"] += 10
        if len(calls) == 3 and missing_choices:
            next(replies)
            raise llm._MissingChoices("Model returned no choices")
        return next(replies)

    emitter = Mock()
    monkeypatch.setattr(graph, "Emitter", lambda _: emitter)
    monkeypatch.setattr(graph, "_begin", Mock(return_value=0))
    monkeypatch.setattr(graph, "trace", Mock(get=Mock(return_value={"visit": "stub"})))
    monkeypatch.setattr(graph, "_finish", Mock())
    monkeypatch.setattr(type(get_settings()), "model_for", lambda *_: "test/model")
    monkeypatch.setattr(llm, "_complete", complete)
    run = graph.station(7)
    if recover:
        result = run({"s": s, "explored": []}, {"configurable": {"thread_id": "test"}})["s"]
        assert result["requirements"] == before["requirements"]
        assert result["research"]["queries"]
        assert all("acme" not in q.casefold() and "@" not in q for q in result["research"]["queries"])
        assert result["meta"]["usage"]["tokens"] == 40
    else:
        with pytest.raises(graph.StationFailure, match="exhausted.*query_planner"):
            run({"s": s, "explored": []}, {"configurable": {"thread_id": "test"}})
        graph._finish.assert_not_called()
    assert s == before
    assert calls[0] == calls[2]
    assert [len(c) for c in calls] == [2, 4, 2, 4]
    emitter.emit.assert_called_once()
    assert emitter.emit.call_args.kwargs["retrying"]


def test_zero_retry_budget_disables_sanitizer_station_reentry(monkeypatch):
    state = new_state("Planning", "Client", [], {}, "live")
    monkeypatch.setattr(get_settings(), "max_retries", 0)
    begin = Mock(return_value=0)
    monkeypatch.setattr(graph, "_begin", begin)
    monkeypatch.setattr(graph, "trace", Mock(get=lambda: {"visit": "first"}))
    emitter = Mock()
    monkeypatch.setattr(graph, "Emitter", lambda _: emitter)
    broken = Mock(side_effect=llm.InvalidModelOutput("Invalid queries"))
    monkeypatch.setitem(stations.STATIONS, 7, broken)
    with pytest.raises(graph.StationFailure, match="Invalid queries"):
        graph.station(7)({"s": state}, {"configurable": {"thread_id": "test"}})
    broken.assert_called_once()
    begin.assert_called_once()
    emitter.emit.assert_not_called()


def test_merger_persists_grounded_history_across_reordered_repairs(monkeypatch):
    s = new_state("Publishing", "Owner", [], {}, "live")
    s["gaps"] = [
        dict(
            id=gid,
            area="feature",
            impact=3,
            blocking=True,
            ask_client=True,
            resolved_by=rid,
            title=gid,
            recommend=f"Proposal for {gid}",
        )
        for gid, rid in [("review", "rule"), ("publish", None), ("archive", None)]
    ]
    answer = "Only a supervisor may release a draft."
    approved = stations.requirement("retention", "Keep past drafts", "approved_scope")
    s["requirements"] = [
        approved,
        stations.requirement(
            "rule",
            answer,
            "client_confirmed",
            from_gap="review",
            grill_ref="pm-guess",
            evidence=[{"source_id": "client-q-review", "quote": answer}],
        ),
    ]
    s["source"]["documents"] = [{"id": "client-q-review", "text": f"Who may release?\n{answer}"}]
    s["client_rounds"] = [
        {
            "round": 1,
            "respondent": "Owner",
            "questions": [
                {"id": "q-review", "text": "Who may release?", "gap_id": "review", "decision_id": "retired"},
                {"id": "q-archive", "text": "When?", "gap_id": "archive", "decision_id": "missing"},
            ],
            "answers": [
                {"question_id": "q-archive", "answer": "I am unsure"},
                {"question_id": "q-review", "answer": answer},
            ],
        }
    ]
    s["decisions"] = [{"id": "retired", "gap_ids": ["archive"], "requirement_id": None, "title": "Archive"}]
    assert rules.decision_errors(s)
    ordered = ["publish", "archive"]

    def merge(_, prompt, schema, inputs):
        assert prompt == "merger"
        return schema(decisions=[schemas.Decision(id="ignored", title=g, gap_ids=[g]) for g in ordered])

    monkeypatch.setattr(stations, "ask", merge)
    stations.s15_merger(s, None)
    historical = copy.deepcopy(s["client_rounds"])
    active = {d["gap_ids"][0]: d["id"] for d in s["decisions"]}
    ordered.reverse()
    s["qa"]["feedback"] = {"15": ["Review links again"]}
    stations.s15_merger(s, None)
    assert {d["gap_ids"][0]: d["id"] for d in s["decisions"]} == active
    assert not rules.decision_errors(s)
    assert s["client_rounds"] == historical
    settled, unclear = historical[0]["questions"]
    assert settled["decision"]["requirement_id"] == "rule"
    assert settled["decision_id"] == settled["decision"]["id"] not in active.values()
    assert unclear["decision_id"] is None and not unclear.get("decision")
    assert s["requirements"][0] == approved
    assert s["requirements"][1]["grill_ref"] == "pm-guess"
    settled = s["client_rounds"][0]["questions"][0]
    settled["decision_id"] = "dangling"
    assert rules.decision_errors(s)
    stations.s15_merger(s, None)
    assert s["client_rounds"] == historical
    assert not rules.decision_errors(s)


def test_answer_integrator_archives_actual_target_independent_of_requirement_order(monkeypatch):
    s = new_state("Publishing", "Owner", [], {}, "live")
    gap = {"id": "review", "area": "feature", "resolved_by": None}
    s["gaps"] = [gap]
    untouchable = stations.requirement("approved", "Past approval", "approved_scope", from_gap="review")
    target = stations.requirement("proposal", "PM proposal", "proposed", from_gap="review", grill_ref="pm-guess")
    s["requirements"] = [untouchable, target]
    s["decisions"] = [
        schemas.Decision(
            id="review-decision", title="Review", gap_ids=["review"], requirement_id="proposal"
        ).model_dump()
    ]
    s["questions"] = [dict(id="question", decision_id="review-decision", gap_id="review", text="Who reviews?")]
    answer = "Only supervisors review."
    s["pending_answers"] = dict(
        respondent="Owner",
        answers=[dict(question_id="question", answer=answer)],
        scope_changed=False,
        idea_decisions=[],
    )
    monkeypatch.setattr(
        stations,
        "ask",
        lambda *args: schemas.AnswerOut.model_validate(
            {
                "mappings": [dict(question_id="question", requirement=answer, resolves=True)],
                "scope_changed": False,
            }
        ),
    )
    stations.s20_answer_integrator(s, None)
    archived = s["client_rounds"][0]["questions"][0]
    assert untouchable["text"] == "Past approval" and untouchable["status"] == "approved_scope"
    assert target["text"] == answer and target["status"] == "client_confirmed"
    assert gap["resolved_by"] == archived["requirement_id"] == archived["decision"]["requirement_id"] == "proposal"
    assert archived["decision"]["settled_by"] == "client-question"


def test_merger_send_back_rejects_a_retry_for_the_previous_review(drive):
    d = drive(research="off")
    d.until("gate2")

    def review_event():
        return [e["id"] for e in d.events if e["type"] == "gate.opened" and e.get("gate") == "gate2"][-1]

    old = review_event()
    request = dict(action="send_back", step=15, note="Check open points", review_event_id=old)
    assert d.gate("gate2", **request).status_code == 202
    d.until("gate2")
    current = review_event()
    assert current > old
    starts = [e for e in d.events if e["type"] == "station.started" and e["station"] == 15]
    assert len(starts) == 2
    assert d.gate("gate2", **request).status_code == 409
    assert review_event() == current
    request["review_event_id"] = current
    assert d.gate("gate2", **request).status_code == 202
    d.until("gate2")
    assert len([e for e in d.events if e["type"] == "station.started" and e["station"] == 15]) == 3
