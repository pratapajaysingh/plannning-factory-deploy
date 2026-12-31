"""Authorization examples through the handoff checks."""

import pytest

from tests.test_planning_integrity import failures, plan

GRANT = "Photographers can remove their own portraits."
ALLOW = "Given a verified photographer, when they remove their own portrait, then it disappears."
DENY = "Given another photographer, when they remove the portrait, then access is denied and it stays unchanged."


def rejected(*examples, requirement=GRANT):
    state = plan(requirement)
    state["slices"][0]["acceptance"] = list(examples)
    return "ownership" in failures(state)


@pytest.mark.parametrize(
    "case",
    [
        ALLOW.replace("their own", "any"),
        ALLOW.replace("photographer", "reviewer"),
        ALLOW.replace("portrait", "album"),
        ALLOW.replace("they", "a reviewer"),
        ALLOW.replace("verified photographer", "photographer with a verified email"),
        ALLOW.replace("verified", "not verified"),
        ALLOW.replace("their own", "someone else's"),
        ALLOW.replace("it disappears", "nothing happens"),
    ],
)
def test_permission_is_bound_to_actor_target_and_result(case):
    assert not rejected(ALLOW, DENY)
    assert rejected(case, DENY)


@pytest.mark.parametrize(
    "case",
    [
        DENY.replace("and it stays unchanged", ""),
        DENY.replace("it stays", "the album stays"),
        DENY.replace("portrait", "album"),
        DENY.replace("another photographer", "a photographer with a missing caption"),
        DENY.replace("denied", "not denied"),
        DENY + " The portrait is removed anyway.",
        DENY.replace("it stays unchanged", "it vanishes"),
        DENY.replace("it stays unchanged", "the portrait is unchanged but its title changes"),
    ],
)
def test_denial_preserves_the_protected_object(case):
    assert rejected(ALLOW, case)


def test_good_examples_cannot_hide_an_unauthorized_change():
    assert rejected(ALLOW, DENY, DENY.replace("it stays unchanged", "the portrait is deleted"))
    assert rejected(ALLOW, DENY, ALLOW.replace("their own", "another"))


def test_approved_proof_is_not_interchangeable_with_identity():
    policy = "Artists can withdraw their own submissions with a matching receipt."
    allow = "Given an artist with a matching receipt, when they withdraw their own submission, then it is withdrawn."
    deny = (
        "Given an artist with an invalid receipt, when they withdraw the submission, "
        "then access is denied and the submission remains intact."
    )
    assert not rejected(allow, deny, requirement=policy)
    for proof in ("a valid token", "a signed-in account", "a matching receipt for an invoice"):
        assert rejected(allow.replace("a matching receipt", proof), deny, requirement=policy)
    assert rejected(allow.replace("an artist with a matching receipt", "a verified artist"), deny, requirement=policy)
    assert rejected(allow, deny.replace("receipt", "address"), requirement=policy)


def test_verified_relationship_to_same_resource():
    allow = "Given a photographer who owns the portrait, when they remove the portrait, then the portrait is removed."
    assert not rejected(allow, DENY)
    assert rejected(allow.replace("owns the portrait", "owns the album"), DENY)
    assert rejected(allow.replace("the portrait is removed", "the album is removed"), DENY)
    assert rejected(
        allow.replace("owns the portrait", "owns the portrait and a reviewer signs in").replace("they", "the reviewer"),
        DENY,
    )
    assert rejected(ALLOW, DENY, requirement=GRANT + " Proof is undecided.")


def test_other_actors_property_is_protected_even_with_a_valid_identity():
    wrong = ALLOW.replace("their own", "another photographer's")
    assert rejected(ALLOW, DENY, wrong)
    assert rejected(ALLOW, DENY.replace("they", "the owner"))
    assert not rejected(ALLOW, wrong.replace("it disappears", "the request is rejected and no changes are made"))


def test_control_may_be_demonstrated_with_seeded_ownership():
    allow = (
        "Given a seeded portrait owned by the photographer, when the photographer removes the portrait, "
        "then it is gone."
    )
    assert not rejected(allow, DENY)
    assert rejected(allow.replace("the photographer,", "the curator,"), DENY)
