import json
from unittest.mock import Mock

import pytest

from factory import gates, llm, render, schemas, stations
from factory.settings import get_settings
from factory.state import new_state


@pytest.fixture
def state():
    request = "Editors upload manuscripts and receive a word count."
    s = new_state("Mobile app", "Client", [{"id": "request", "text": request}], {}, "mock")
    s["meta"]["category"] = "mobile app"
    s["requirements"] = [stations.requirement("R1", request, "client_confirmed")]
    return s


def test_analyst_writes_failure_question_and_griller_cannot_skip_it(state, monkeypatch):
    state["meta"]["llm_mode"] = "live"
    monkeypatch.setattr(type(get_settings()), "model_for", lambda *_: "test/model")
    gap = dict(
        title="Unreadable file",
        area="core_edge_cases",
        why="Counts must be accurate.",
        kind="missing",
        ask="What if a manuscript is unreadable?",
        recommend="Reject the manuscript and let the editor upload another copy.",
    )
    replies = Mock(side_effect=['{"gaps":[]}', json.dumps({"gaps": [gap]}), '{"question":null}'])
    monkeypatch.setattr(llm, "_complete", replies)
    stations.s3_gap_analyst(state, None)
    question = stations.next_grill_question(state)
    assert replies.call_count == 3
    data = replies.call_args_list[0].args[1][1]["content"]
    assert "upload manuscripts" in data
    assert all(k not in data for k in ('"ask":', '"recommend":', '"options":'))
    assert (question["text"], question["recommended"]) == (gap["ask"], gap["recommend"])


@pytest.mark.parametrize("queries", [["app features", "manuscripts word count"], ["mobile app"]])
def test_first_search_uses_task_even_when_planner_is_generic(state, monkeypatch, queries):
    planner = Mock(return_value=schemas.QueryOut(queries=queries))
    monkeypatch.setattr(stations, "ask", planner)
    stations.s7_sanitizer(state, None)
    assert "category" not in planner.call_args.args[-1]
    assert "manuscripts" in planner.call_args.args[-1]["job"]
    assert "word count" in state["research"]["queries"][0]


def test_restatements_and_unreviewed_ideas_leave_no_suggestions(state, monkeypatch):
    descriptions = ["Editors upload manuscripts and receive a word count", "Count words in submitted drafts", "Other"]
    ideas = [
        schemas.Idea(
            id=f"I{n}",
            title="Counter",
            bucket="improve",
            basis="hypothesis",
            description=d,
            requirement_id="R1",
            job_help="Count faster",
            hero=True,
        ).model_dump()
        for n, d in enumerate(descriptions)
    ]
    state["innovation"]["ideas"] = ideas
    scores = [
        schemas.IdeaScore(
            idea_id=f"I{n}", value=5, effort=1, fit=5, release="MVP", reason="Fits", restates_requirement=bool(n)
        )
        for n in range(2)
    ]
    monkeypatch.setattr(stations, "ask", Mock(return_value=schemas.CriticOut(scores=scores)))
    stations.s13_critic(state, None)
    assert all(i["status"] == "rejected" and i["release"] == "Cut" for i in ideas)
    assert state["innovation"]["hero_idea"] is None
    assert "No new ideas to suggest" in render.brief_markdown(state)


@pytest.mark.parametrize("count", range(6))
def test_gate_accepts_up_to_five_products(state, count):
    products = [dict(name=str(i), url=f"https://p{i}.example.org") for i in range(count)]
    result = gates.validate("gate1", dict(action="approve", competitors=products), state)
    assert len(result["competitors"]) == count


def test_no_results_continues_without_padding(drive, monkeypatch):
    monkeypatch.setattr(stations, "search_provider", lambda _: Mock(search=Mock(return_value=[])))
    d = drive()
    d.until("gate1")
    assert d.payload()["candidates"] == []
    d.step("gate1")
    d.until("completed")
    assert d.state["research"]["competitors"] == []
    assert "No comparable product found." in d.state["brief"]["markdown"]
    assert "No new ideas to suggest." in d.state["brief"]["markdown"]


def test_explorer_wrapped_response_uses_one_call(state, monkeypatch):
    state["meta"]["llm_mode"] = "live"
    monkeypatch.setattr(type(get_settings()), "model_for", lambda *_: "test/model")
    payload = dict(features=["Word count"], flow=[], flow_basis="inferred", complaints=[])
    provider = Mock(return_value=json.dumps(dict(properties=payload)))
    monkeypatch.setattr(llm, "_complete", provider)
    assert llm.ask(state, "explorer", schemas.ExplorerOut, {}).model_dump() == payload
    provider.assert_called_once()


def test_griller_selects_but_does_not_replace_analyst_wording(state, monkeypatch):
    gap = schemas.Gap(
        id="G1",
        title="Source",
        kind="missing",
        area="core_data_source",
        why="A source is needed",
        ask="Which manuscript file types can editors upload?",
        recommend="Accept plain text manuscripts initially.",
    )
    state["gaps"] = [gap.model_dump()]
    selection = schemas.GrillQuestion(
        gap_id="G1", text="What source?", recommended="A database", why="Source", evidence="Proposal"
    )
    monkeypatch.setattr(stations, "ask", Mock(return_value=schemas.GrillOut(question=selection)))
    q = stations.next_grill_question(state)
    assert (q["text"], q["recommended"]) == (gap.ask, gap.recommend)


def test_empty_ideator_response_reaches_brief(state, monkeypatch):
    replies = Mock(
        side_effect=[
            schemas.IdeateOut(ideas=[], design_directions=[]),
            schemas.CriticOut(scores=[]),
            schemas.LookAlikeOut(look_alike_ids=[]),
        ]
    )
    monkeypatch.setattr(stations, "ask", replies)
    stations.s12_ideator(state, None)
    stations.s13_critic(state, None)
    stations.s14_originality(state, None)
    assert state["innovation"]["originality_report"]["passed"]
    assert "No new ideas to suggest" in render.brief_markdown(state)


def test_complete_failure_clause_needs_no_question(state, monkeypatch):
    quote = "Reject corrupt input and keep revision 17 unchanged."
    state["source"]["documents"][0]["text"] += " " + quote
    state["meta"]["llm_mode"] = "live"
    monkeypatch.setattr(type(get_settings()), "model_for", lambda *_: "test/model")
    replies = Mock(
        side_effect=[json.dumps({"gaps": [], "failure_quote": text}) for text in ["Fabricated clause", quote]]
    )
    monkeypatch.setattr(llm, "_complete", replies)
    stations.s3_gap_analyst(state, None)
    assert replies.call_count == 2
    assert state["grill"]["failure_quote"] == quote
    assert stations.next_grill_question(state) is None


@pytest.mark.parametrize("number", range(10))
def test_single_failure_gap_paired(state, monkeypatch, number):
    state["meta"]["llm_mode"] = "live"
    state["gaps"] = [
        dict(
            id="G1",
            area="core_edge_cases",
            ask=f"What if revision {number} cannot open?",
            why="Recovery unspecified",
            recommend=f"Restore revision {number}.",
        )
    ]
    rank = Mock(return_value=schemas.GrillOut(question=None))
    monkeypatch.setattr(stations, "ask", rank)
    monkeypatch.setattr(get_settings(), "direct_single_gap", False)
    control = stations.next_grill_question(state)
    assert rank.call_count == 1
    monkeypatch.setattr(get_settings(), "direct_single_gap", True)
    assert stations.next_grill_question(state) == control
    assert rank.call_count == 1
