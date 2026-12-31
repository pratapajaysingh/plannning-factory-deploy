"""Operation, resource and decision checks at the planning and handoff boundaries."""

import pytest

from factory import acceptance
from tests.test_planning_integrity import failures, plan

ADD = "Given a librarian, when they add a catalogue, then the catalogue appears."
EDIT = "Given a seeded catalogue, when a librarian modifies it, then its new name persists."


@pytest.mark.parametrize("separator", [", ", " and ", "; ", ". "])
def test_authority_tracks_each_actor_in_positive_and_negative_clauses(separator):
    text = separator.join(("Editors create articles", "moderators delete comments", "editors cannot delete comments"))
    state = plan(text)
    create = "Given an editor, when they create an article, then the article appears."
    delete = "Given a moderator and a seeded comment, when they delete the comment, then it disappears."
    deny = (
        "Given an editor and a seeded comment, when they delete the comment, "
        "then access is denied and it stays unchanged."
    )
    state["slices"][0]["acceptance"] = [create, delete, deny]
    assert not failures(state)
    state["slices"][0]["acceptance"].append(delete.replace("a moderator", "an editor"))
    assert "lifecycle" in failures(state)
    state["slices"][0]["acceptance"] = [create, delete, deny.replace("stays unchanged", "disappears")]
    assert "lifecycle" in failures(state)


def test_qualified_role_names_do_not_inherit_another_roles_grant():
    state = plan("Finance managers edit invoices but audit managers cannot edit invoices.")
    allow = "Given a finance manager, when they edit an invoice, then it is updated."
    deny = "Given an audit manager, when they edit an invoice, then access is denied and it stays unchanged."
    state["slices"][0]["acceptance"] = [allow, deny]
    assert not failures(state)
    state["slices"][0]["acceptance"] = [allow, deny, allow.replace("finance", "audit")]
    assert "lifecycle" in failures(state)


def test_coordinated_actors_can_share_one_explicit_operation():
    state = plan("Editors and moderators can edit articles. Reviewers cannot edit articles.")
    good = "Given an editor, when they edit the article, then it is updated."
    denied = "Given a reviewer, when they edit the article, then access is denied and it stays unchanged."
    state["slices"][0]["acceptance"] = [good, good.replace("an editor", "a moderator"), denied]
    assert not failures(state)


def test_lifecycle_fallback_requires_a_link_to_the_requirement():
    requirements = plan("Librarians manage catalogues.")["requirements"]
    gap = {"area": "core_lifecycle", "requirement_ids": []}
    assert [draft["requirement_ids"] for draft in acceptance.unresolved_decisions(requirements, [gap])] == [["A"]]
    gap["requirement_ids"] = ["B", "A"]
    assert not acceptance.unresolved_decisions(requirements, [gap])


@pytest.mark.parametrize(
    "example",
    [
        ADD,
        EDIT.replace("modifies it", "modifies a profile"),
        EDIT.replace("librarian", "guest"),
        EDIT.replace("its new name persists", "the profile is updated"),
        EDIT.replace("its new name persists", "nothing happens"),
    ],
)
def test_single_operation_requires_the_right_actor_resource_and_observable_effect(example):
    state = plan("Librarians may update catalogues.")
    state["slices"][0]["acceptance"] = [EDIT]
    assert not failures(state)
    state["slices"][0]["acceptance"] = [example]
    assert "lifecycle" in failures(state)


@pytest.mark.parametrize("exclusion", ["", " They must not remove catalogues.", " Removal is prohibited."])
def test_correct_scenarios_cannot_hide_extra_permissions(exclusion):
    state = plan("Librarians can create and edit catalogues." + exclusion)
    examples = state["slices"][0]["acceptance"] = [
        ADD,
        EDIT,
        "Given a librarian, when they delete a catalogue, then the request is denied and it stays unchanged.",
    ]
    assert not failures(state)
    examples.append("Given a librarian, when they delete a catalogue, then it disappears.")
    assert "lifecycle" in failures(state)


def test_management_does_not_imply_removal_or_override_create_only():
    state = plan("Librarians manage catalogues. Librarians may only add catalogues.")
    cases = state["slices"][0]["acceptance"] = [ADD]
    assert not failures(state)
    cases.append(EDIT)
    assert "lifecycle" in failures(state)
    state["requirements"][0]["text"] = "Librarians maintain catalogues."
    assert not failures(state)
    cases.append("Given a librarian, when they remove a catalogue, then it disappears.")
    assert "lifecycle" in failures(state)


@pytest.mark.parametrize(
    "broken",
    [
        None,
        "Given a missing name, when a librarian edits the catalogue, then the request is rejected.",
        "Given an invalid name, when a librarian edits the catalogue, then the request is rejected "
        "and the draft stays intact.",
        "Given a missing name, when a librarian edits the profile, then the request is rejected "
        "and the draft stays intact.",
        "Given a missing name, when a librarian edits the catalogue, then the request is rejected "
        "and the draft is lost.",
    ],
)
def test_validation_requires_the_named_failure_and_recovery(broken):
    state = plan("Librarians edit catalogues. Reject missing names without losing the draft.")
    cases = state["slices"][0]["acceptance"] = [
        EDIT,
        "Given a missing name, when a librarian edits the catalogue, then the request is rejected "
        "and the draft stays intact.",
    ]
    assert not failures(state)
    cases.pop()
    if broken:
        cases.append(broken)
    assert "lifecycle" in failures(state)
