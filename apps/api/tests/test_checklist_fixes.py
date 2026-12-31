"""Regression tests for Planning Factory fix checklist items 1-9."""

from typing import Any

import pytest

from factory import settings, stations
from factory.state import new_state

RECIPE_REQUEST = (
    "i want to make a app where i can input the number of people and select the dish "
    "i want to make then i will get the step by step recipe for the making and also "
    "get the amount accordingly."
)


def test_item1_core_loop_areas_and_budget_priority() -> None:
    for project_type in ("generic", "mobile_app", "website_redesign"):
        areas = {a["id"]: a for a in settings.get_checklist(project_type)}
        for core_id in ("core_input", "core_data_source", "core_processing", "core_output", "core_edge_cases"):
            assert core_id in areas, f"{core_id} missing from {project_type} checklist"
        assert areas["budget"]["blocking"] is False and areas["budget"]["impact"] <= 2
        assert areas["deadline"]["blocking"] is False and areas["deadline"]["impact"] <= 2


def test_item1_core_loop_asked_before_budget_date_approver() -> None:
    docs = [{"id": "request", "name": "Request", "text": RECIPE_REQUEST}]
    s = new_state("Recipe App", "Client", docs, {"research": "off", "innovation": False, "tech_review": False}, "mock")
    stations.s1_intake(s, type("E", (), {"emit": lambda *a, **kw: None})())
    stations.s2_extractor(s, type("E", (), {"emit": lambda *a, **kw: None})())
    stations.s3_gap_analyst(s, type("E", (), {"emit": lambda *a, **kw: None})())

    gap_areas = {g["area"] for g in s["gaps"]}
    assert {"core_data_source", "core_processing", "core_output", "core_edge_cases"} <= gap_areas

    # Even if budget/deadline/approver gaps exist, Griller must ask core-loop questions first.
    asked_areas: list[str] = []
    for _ in range(5):
        q = stations.next_grill_question(s)
        if not q:
            break
        gap = next(g for g in s["gaps"] if g["id"] == q["gap_id"])
        asked_areas.append(gap["area"])
        s["grill"]["current"] = q
        stations.apply_grill_answer(s, {"action": "answer", "answer": q["recommended"], "has_authority": True})

    assert "core_data_source" in asked_areas
    assert "core_processing" in asked_areas
    for ctx_area in ("budget", "deadline", "approver"):
        if ctx_area in asked_areas:
            ctx_idx = asked_areas.index(ctx_area)
            assert asked_areas.index("core_data_source") < ctx_idx
            assert asked_areas.index("core_processing") < ctx_idx


def test_item2_scout_prompt_has_no_ai_workflow_hardcoding() -> None:
    prompt_text = (settings.API_ROOT / "prompts" / "scout.v2.md").read_text(encoding="utf-8")
    assert "ai workflows" not in prompt_text.lower()


def test_item2_research_builds_job_queries_and_drops_low_fit_competitors(monkeypatch: pytest.MonkeyPatch) -> None:
    from factory import schemas

    docs = [{"id": "request", "name": "Request", "text": RECIPE_REQUEST}]
    s = new_state(
        "Recipe Scaler", "Client", docs, {"research": "on", "innovation": False, "tech_review": False}, "mock"
    )
    s["meta"].update(category="mobile app", confidence=0.8)
    s["requirements"] = [
        {
            "id": "R1",
            "text": "Input number of people and select dish to get scaled step-by-step recipe",
            "status": "client_confirmed",
        }
    ]
    captured_inputs: dict[str, Any] = {}

    def fake_ask(state: dict[str, Any], prompt: str, schema: Any, inputs: dict[str, Any]) -> Any:
        captured_inputs[prompt] = inputs
        if prompt == "query_planner":
            return schemas.QueryOut(queries=["recipe scaling app by servings", "step by step cooking app"])
        if prompt == "scout":
            return schemas.ScoutOut(
                competitors=[
                    schemas.RankedCompetitor(
                        name="ChefCost POS",
                        url="https://example.com/chefcost",
                        category="restaurant costing",
                        one_liner="Restaurant food costing and POS inventory tool.",
                        job_fit_score=1,
                        fit_reason="Built for restaurant costing and POS, not home recipe scaling.",
                    ),
                    schemas.RankedCompetitor(
                        name="ScaleDish",
                        url="https://example.com/scaledish",
                        category="recipe app",
                        one_liner="Scales dish ingredient quantities by servings with step-by-step instructions.",
                        job_fit_score=5,
                        fit_reason="Directly scales recipe amounts by number of people with step-by-step cooking.",
                    ),
                ]
            )
        raise AssertionError(f"Unexpected prompt: {prompt}")

    class FakeSearch:
        def search(self, queries: list[str]) -> list[dict[str, str]]:
            return [
                {"name": "ChefCost POS", "url": "https://example.com/chefcost", "snippet": "Restaurant costing POS"},
                {"name": "ScaleDish", "url": "https://example.com/scaledish", "snippet": "Scale recipes by servings"},
            ]

    monkeypatch.setattr(stations, "ask", fake_ask)
    monkeypatch.setattr(stations, "search_provider", lambda _mode: FakeSearch())
    em = type("E", (), {"emit": lambda *a, **kw: None})()

    stations.s7_sanitizer(s, em)
    assert "requirements" in captured_inputs["query_planner"]

    stations.s8_scout(s, em)
    assert "requirements" in captured_inputs["scout"]
    kept_names = [c["name"] for c in s["research"]["candidates"]]
    assert kept_names == ["ScaleDish"]
    assert s["research"]["candidates"][0]["fit_reason"]


def test_item3_needs_and_ideas_cite_client_req_and_cap_at_two(monkeypatch: pytest.MonkeyPatch) -> None:
    from factory import schemas

    docs = [{"id": "request", "name": "Request", "text": RECIPE_REQUEST}]
    s = new_state("Recipe Scaler", "Client", docs, {"research": "on", "innovation": True, "tech_review": False}, "mock")
    s["requirements"] = [
        {
            "id": "R1",
            "text": "Scale recipe amounts by number of people",
            "status": "client_confirmed",
            "evidence": [{"quote": "get the amount accordingly", "source_id": "request"}],
        },
        {"id": "R2", "text": "Internal PM note", "status": "internally_confirmed", "grill_ref": "Q1"},
    ]
    s["research"]["synthesis"] = {
        "summary": "Studied 2 recipe apps",
        "features": ["Scaling"],
        "table_stakes": ["Scaling"],
        "flow": [],
    }
    s["research"]["competitors"] = [
        {"name": "ScaleDish", "features": ["Scaling"], "complaints": [], "palette": ["#112233"]}
    ]

    def fake_ask(state: dict[str, Any], prompt: str, schema: Any, inputs: dict[str, Any]) -> Any:
        if prompt == "abstractor":
            return schemas.AbstractOut(
                needs=[
                    schemas.Need(
                        id="N1",
                        need="Accurate scaling",
                        job="When cooking for guests, I want scaled amounts.",
                        requirement_id="R1",
                    ),
                    schemas.Need(
                        id="N2", need="Invalid ref", job="When paying, I want checkout.", requirement_id="R999"
                    ),
                    schemas.Need(
                        id="N3", need="Internal ref", job="When managing, I want internal.", requirement_id="R2"
                    ),
                ],
                pain_points=["Hard to scale fractions"],
            )
        if prompt == "ideator":
            return schemas.IdeateOut(
                hero_title="Unit converter",
                ideas=[
                    schemas.IdeaDraft(
                        title="Unit converter",
                        description="Convert cups to grams when scaling.",
                        bucket="improve",
                        basis="need",
                        link="N1",
                        requirement_id="R1",
                        job_help="Helps users scale ingredient amounts accurately.",
                    ),
                    schemas.IdeaDraft(
                        title="Fractional rounding",
                        description="Round awkward fractions to kitchen spoons.",
                        bucket="differentiate",
                        basis="need",
                        link="N1",
                        requirement_id="R1",
                        job_help="Makes scaled recipe amounts practical to measure.",
                    ),
                    schemas.IdeaDraft(
                        title="Step timer",
                        description="Inline timer next to each recipe step.",
                        bucket="improve",
                        basis="need",
                        link="N1",
                        requirement_id="R1",
                        job_help="Helps users follow step-by-step recipe instructions.",
                    ),
                    schemas.IdeaDraft(
                        title="PDF export",
                        description="Export recipe as PDF.",
                        bucket="adopt",
                        basis="need",
                        link="N1",
                        requirement_id="R1",
                        job_help="Lets users print the recipe.",
                    ),
                    schemas.IdeaDraft(
                        title="Paywall",
                        description="Charge monthly subscription.",
                        bucket="adopt",
                        basis="need",
                        link="N1",
                        requirement_id="R999",
                        job_help="Monetizes the app.",
                    ),
                    schemas.IdeaDraft(
                        title="No job help",
                        description="Some extra feature.",
                        bucket="adopt",
                        basis="need",
                        link="N1",
                        requirement_id="R1",
                        job_help="",
                    ),
                ],
                design_directions=[
                    schemas.DesignDirection(
                        name="Clean", mood="Calm", palette=["#114422", "#F5F5F5", "#222222", "#AA5500"]
                    ),
                ],
            )
        if prompt == "critic":
            return schemas.CriticOut(
                scores=[
                    schemas.IdeaScore(
                        idea_id="I1",
                        value=5,
                        effort=2,
                        fit=5,
                        release="MVP",
                        reason="Core scaling help.",
                        restates_requirement=False,
                        helps_job=True,
                    ),
                    schemas.IdeaScore(
                        idea_id="I2",
                        value=4,
                        effort=2,
                        fit=5,
                        release="MVP",
                        reason="Helps measure scaled amounts.",
                        restates_requirement=False,
                        helps_job=True,
                    ),
                    schemas.IdeaScore(
                        idea_id="I3",
                        value=3,
                        effort=2,
                        fit=4,
                        release="v2",
                        reason="Nice step helper.",
                        restates_requirement=False,
                        helps_job=True,
                    ),
                    schemas.IdeaScore(
                        idea_id="I4",
                        value=2,
                        effort=2,
                        fit=2,
                        release="v2",
                        reason="Scope creep, not core job.",
                        restates_requirement=False,
                        helps_job=False,
                    ),
                ]
            )
        raise AssertionError(f"Unexpected prompt: {prompt}")

    monkeypatch.setattr(stations, "ask", fake_ask)
    em = type("E", (), {"emit": lambda *a, **kw: None})()

    stations.s11_abstractor(s, em)
    assert [n["id"] for n in s["innovation"]["needs"]] == ["N1"]

    stations.s12_ideator(s, em)
    proposed_titles = [i["title"] for i in s["innovation"]["ideas"]]
    assert "Paywall" not in proposed_titles
    assert "No job help" not in proposed_titles
    assert all(i["status"] == "suggested" for i in s["innovation"]["ideas"])

    stations.s13_critic(s, em)
    kept = [i for i in s["innovation"]["ideas"] if i["status"] == "suggested" and i["release"] != "Cut"]
    assert len(kept) <= 2
    assert {i["title"] for i in kept} == {"Unit converter", "Fractional rounding"}
    assert "PDF export" not in {i["title"] for i in kept}


def test_item4_qa_blocks_without_named_override_and_blocks_export(client: Any) -> None:
    from factory import db, gates, graph

    res = client.post(
        "/api/projects",
        json={"title": "Recipe App", "client_name": "Client", "raw_text": RECIPE_REQUEST},
    )
    assert res.status_code == 201
    pid = res.json()["id"]

    # Force a failing handoff check in the project's latest state snapshot.
    s = new_state(
        "Recipe App",
        "Client",
        [{"id": "request", "name": "Request", "text": RECIPE_REQUEST}],
        {"research": "off", "innovation": False, "tech_review": True},
        "mock",
    )
    s["prd"] = {
        "problem": "P",
        "goals": ["G"],
        "non_goals": [],
        "users": ["U"],
        "metrics": ["M"],
        "markdown": "# PRD\n",
    }
    s["baseline"] = {
        "type": "client_approved",
        "approved_by": "Dana",
        "at": "now",
        "version": 1,
        "assumptions": [],
        "open_blockers": [],
        "requirement_ids": ["R1"],
    }
    s["slices"] = [
        {
            "id": "S0",
            "title": "Tracer",
            "goal": "G",
            "layers": ["ui", "api"],
            "traces": ["R1"],
            "depends_on": [],
            "acceptance": ["Given x, when y, then z."],
            "excludes": ["None"],
            "mode": "afk",
            "tracer": True,
        }
    ]
    s["qa"]["passed"] = False
    s["qa"]["checks"] = [{"id": "quotes", "passed": False}]
    s["qa"]["handoff"] = [
        {
            "id": "coverage",
            "title": "Every approved MVP requirement is covered",
            "passed": False,
            "detail": "Not covered: R2",
        }
    ]

    # Gate 2 blocks approval when brief QA failed without override + name + reason.
    with pytest.raises(gates.GateError):
        gates.validate("gate2", {"action": "approve"}, s)
    with pytest.raises(gates.GateError):
        gates.validate("gate2", {"action": "approve", "override": True, "approver": "Dana", "note": ""}, s)

    # Gate 4 blocks approval without override + name + non-empty reason.
    with pytest.raises(gates.GateError):
        gates.validate("gate4", {"action": "approve", "override": True}, s)
    with pytest.raises(gates.GateError):
        gates.validate("gate4", {"action": "approve", "override": True, "approver": "Dana", "note": "   "}, s)

    # Persist snapshot with failing handoff QA and no override -> exports must be blocked (409).
    with db.session() as session:
        run = db.Run(id="run-item4", project_id=pid, status="waiting_human", options={}, quest={})
        session.add(run)
        session.flush()
        session.add(db.StateSnapshot(run_id=run.id, version=1, state=s, station=24))
        session.commit()

    for body in (
        {"format": "csv", "what": "slices"},
        {"format": "json", "what": "slices"},
        {"format": "md", "what": "prd"},
    ):
        exp = client.post(f"/api/projects/{pid}/export", json=body)
        assert exp.status_code == 409, f"Expected 409 for {body}, got {exp.status_code}"

    # With name and non-empty reason, override succeeds, records who+why, and unblocks export.
    cleaned = gates.validate(
        "gate4", {"action": "approve", "override": True, "approver": "Dana", "note": "Accepted risk"}, s
    )
    graph._apply_gate4(s, cleaned, lambda *a, **kw: None)
    assert s["qa"]["handoff_override"] is True
    assert s["qa"]["handoff_override_record"] == {"by": "Dana", "reason": "Accepted risk"}

    with db.session() as session:
        snap = session.query(db.StateSnapshot).filter_by(run_id="run-item4").one()
        snap.state = s
        session.commit()

    assert client.post(f"/api/projects/{pid}/export", json={"format": "csv", "what": "slices"}).status_code == 200
    assert client.post(f"/api/projects/{pid}/export", json={"format": "json", "what": "slices"}).status_code == 200
