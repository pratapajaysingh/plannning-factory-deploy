import copy

import pytest

from factory import schemas, stations
from factory.llm import RecoverableError
from tests.test_planning_integrity import failures, item, plan


def test_ambiguous_patch_rejected_before_merging_duplicate_ids():
    s = plan()
    s["slices"].insert(0, item("S0", "B", "Given a folder, when opened, then show files."))
    before = copy.deepcopy(s)
    assert stations._apply_slice_repair(s, schemas.SliceRepairOut()) == before["slices"]
    assert "dag" in failures(s)
    with pytest.raises(RecoverableError, match="duplicate"):
        stations._apply_slice_repair(s, schemas.SliceRepairOut(slices=[s["slices"][1]]))
    assert s == before


@pytest.mark.parametrize(
    "given,independent",
    [
        ("a seeded operator and a preloaded approved transfer", True),
        ("an approved transfer fixture and a seeded operator", True),
        ("a seeded operator with an approved transfer", False),
        ("a transfer approved by staff before a fixture was loaded", False),
        ("a seeded transfer that staff approved through the console", False),
        ("a seeded operator approved a transfer", False),
        ("a seeded operator and a transfer approved in production", False),
        ("an approved transfer is seeded", True),
        ("an approved transfer, plus a preloaded operator", False),
        ("a seeded operator who has submitted a transfer", False),
    ],
)
def test_fixture_must_supply_the_required_state(given, independent):
    s = plan("Display transfers.")
    first = s["slices"][0]
    first["acceptance"] = [f"Given {given}, when opened, then display the transfer."]
    s["slices"].append(item("S1", "A", "Given a draft, when submitted, then show it."))
    assert ("tracer" not in failures(s)) == independent
    patch = schemas.SliceRepairOut(slices=[{**first, "depends_on": ["S1"]}])
    s["slices"] = stations._apply_slice_repair(s, patch)
    tracer = next(x for x in s["slices"] if x["tracer"])
    assert tracer["depends_on"] == ([] if independent else ["S1"])
    assert ("tracer" not in failures(s)) == independent


@pytest.mark.parametrize("dependency", ["S0", "S9", "S1"])
def test_fixture_never_erases_invalid_or_explicit_dependencies(dependency):
    s = plan()
    first = s["slices"][0]
    if dependency == "S1":
        s["slices"].append(item("S1", "A", "Given a draft, when submitted, then show it."))
        first["acceptance"] = ["Given a seeded S1 record, when opened, then show its title."]
    patch = schemas.SliceRepairOut(slices=[{**first, "depends_on": [dependency]}])
    s["slices"] = stations._apply_slice_repair(s, patch)
    assert next(x for x in s["slices"] if x["tracer"])["depends_on"] == [dependency]
    assert "tracer" in failures(s)


def test_repair_preserves_approved_traces_even_when_not_required_for_mvp():
    s = plan()
    s["requirements"].append({**stations.requirement("B", "Show provenance", "approved_scope"), "release": "Later"})
    s["baseline"]["requirement_ids"].append("B")
    s["slices"][0]["traces"].append("B")
    before = copy.deepcopy(s)
    with pytest.raises(RecoverableError, match="lose approved trace"):
        stations._apply_slice_repair(s, schemas.SliceRepairOut(remove_traces={"S0": ["B"]}))
    assert s == before


@pytest.mark.parametrize("setup,independent", [("reader", False), ("article", True)])
def test_action_object_needs_its_own_fixture_before_dropping_an_edge(setup, independent):
    s = plan()
    first = s["slices"][0]
    first["acceptance"] = [f"Given a seeded {setup}, when they open an article, then show its title."]
    s["slices"].append(item("S1", "A", "Given a draft, when published, then display the article."))
    patch = schemas.SliceRepairOut(slices=[{**first, "depends_on": ["S1"]}])
    s["slices"] = stations._apply_slice_repair(s, patch)
    tracer = next(x for x in s["slices"] if x["tracer"])
    assert tracer["depends_on"] == ([] if independent else ["S1"])
