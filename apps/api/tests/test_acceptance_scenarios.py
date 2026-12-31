"""Acceptance array shape and safe GWT normalization."""

import pytest

from factory import rules, stations
from factory.schemas import Slice, SliceOut, normalize_acceptance_scenarios
from tests.test_planning_integrity import plan


def test_complete_triplets_join_without_rewriting_or_reordering_text():
    values = [
        "Given: clock fixed at 2032-02-03T09:00 UTC; event E1 has 1 slot.",
        "When: student S1 registers for event E1.",
        'Then: confirmation "Registered" appears and one registration is stored.',
        "Given a full event, when another student registers, then the request is rejected.",
    ]
    normalized = normalize_acceptance_scenarios(values)
    assert normalized == [
        " ".join(values[:3]),
        values[3],
    ]
    assert normalize_acceptance_scenarios(normalized) == normalized
    parsed = Slice(
        id="S0",
        title="Register",
        goal="Confirm registration",
        layers=["ui", "api"],
        traces=["R1"],
        acceptance=values,
    )
    assert parsed.acceptance == normalized
    assert SliceOut(slices=[parsed]).slices[0].acceptance == normalized


@pytest.mark.parametrize(
    "values",
    [
        ["Given: setup", "When: action"],
        ["When: action", "Given: setup", "Then: outcome"],
        ["Given: setup", "Then: outcome", "When: action"],
        ["Given: setup", "When: action", "Then: "],
        ["Given setup, when action, then outcome, when another action, then another result."],
        ["Given: setup", "When: action", "Then: outcome", "Then: extra outcome"],
        ["Given setup and when action"],
    ],
)
def test_incomplete_or_ambiguous_scenarios_are_rejected(values):
    with pytest.raises(ValueError):
        normalize_acceptance_scenarios(values)


def test_validator_rejects_incomplete_scenario_from_model_output():
    with pytest.raises(ValueError, match="Given, When, Then"):
        SliceOut.model_validate(
            {
                "slices": [
                    {
                        "id": "S0",
                        "title": "Register",
                        "goal": "Register a student",
                        "layers": ["ui", "api"],
                        "traces": ["R1"],
                        "acceptance": ["Given a student", "When they register"],
                    }
                ]
            }
        )


@pytest.mark.parametrize(
    "domain,examples",
    [
        (
            "room",
            [
                "Given: room R1 is available.",
                "When: a visitor books room R1.",
                "Then: booking B1 is stored.",
                "Given: room R2 has no seats.",
                "When: a visitor books room R2.",
                "Then: the booking is rejected and no record is created.",
            ],
        ),
        (
            "article",
            [
                "Given: article A1 is published.",
                "When: reader M1 opens article A1.",
                "Then: its title is shown.",
            ],
        ),
    ],
)
def test_normalizes_multiple_scenarios_across_unrelated_domains(domain, examples):
    expected = [" ".join(examples[index : index + 3]) for index in range(0, len(examples), 3)]
    assert len(expected) > 0 and domain
    assert normalize_acceptance_scenarios(examples) == expected


def test_safe_normalization_clears_representation_finding_without_model_call(monkeypatch):
    state = plan("Readers see article titles.")
    state["meta"]["llm_mode"] = "live"
    state["slices"][0]["acceptance"] = ["Given a seeded article.", "When the reader opens it.", "Then show its title."]
    acceptance_finding = rules.check(
        "acceptance", "Every issue has Given/When/Then criteria", ["S0"], "Fix criteria in", 23
    )
    state["qa"]["handoff"] = [acceptance_finding]
    state["qa"]["feedback"] = {"23": [f"{acceptance_finding['label']}. {acceptance_finding['detail']}"]}
    monkeypatch.setattr(
        stations, "ask", lambda *_: pytest.fail("representation-only normalization must not call a provider")
    )
    stations.s23_slicer(state, None)
    assert state["slices"][0]["acceptance"] == [
        "Given a seeded article. When the reader opens it. Then show its title."
    ]
    assert not any(not check["passed"] for check in rules.handoff_checks(state, 2))
