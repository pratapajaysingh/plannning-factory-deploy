"""Temporal evidence at the handoff boundary."""

import pytest

from tests.test_planning_integrity import failures, plan


@pytest.mark.parametrize(
    "given,then,bad",
    [
        ("a lease expiring yesterday", "grant access", True),
        ("a lease expired yesterday", "reject the warning but grant access", True),
        ("a lease expired yesterday", "access is refused", False),
        ("a lease expires on 2031-04-02 and the clock is fixed at 2031-04-02", "deny access", False),
        ("a lease expires on 2031-04-02 and the clock is fixed at 2031-04-02", "allow access", True),
        ("clock=2031-04-02, issued on 2020-03-01, expiry: 2031-04-03", "access is granted", False),
        ("clock=2031-04-02, issued on 2020-03-01, expiry: 2031-04-01", "access is granted", True),
        ("a lease created yesterday that expires tomorrow", "allow access", False),
        ("a lease expires tomorrow and was issued on 2001-01-01", "allow access", False),
        ("a lease expires on 2031-04-01 and a reminder is due tomorrow", "allow access", True),
    ],
)
def test_clock_and_outcome(given, then, bad):
    state = plan("Validate leases.")
    state["slices"][0]["acceptance"] = [f"Given {given}, when checked, then {then}."]
    assert ("time" in failures(state)) is bad


def test_traced_expiry_policy_requires_each_approved_outcome():
    state = plan("Grant access before expiration. At or after expiration, refuse access.")
    cases = state["slices"][0]["acceptance"] = [
        "Given a lease expires in two hours, when checked, then grant access.",
        "Given a lease expired two days ago, when checked, then refuse access.",
        "Given a lease expires exactly now, when checked, then refuse access.",
    ]
    assert "time" not in failures(state)
    for _ in range(3):
        case = cases.pop()
        assert "time" in failures(state)
        cases.insert(0, case)


def test_expiry_coverage_is_scoped_to_the_requirement():
    state = plan("Allow valid leases and deny expired ones.")
    issue = state["slices"][0]
    issue["acceptance"] = ["Given a lease expires tomorrow, when checked, then allow access."]
    state["slices"].append(
        dict(
            issue,
            id="S1",
            traces=["B"],
            acceptance=["Given a lease expired yesterday, when checked, then deny access."],
        )
    )
    assert "time" in failures(state)
    state["slices"][1]["traces"] = ["A"]
    assert "time" not in failures(state)
    issue["acceptance"] = ["Given a valid lease and a report due tomorrow, when checked, then allow access."]
    assert "time" in failures(state)


@pytest.mark.parametrize(
    "given,then,bad",
    [
        ("a lease that expires in two weeks", "record a request", True),
        ("a lease that expires tomorrow", "grant access but deny access", True),
        ("a lease valid until tomorrow", "access is authorized", False),
        ("a lease valid until tomorrow", "record approval", False),
        ("a lease valid until 2027-01-01T01:00:00+02:00, clock at 2027-01-01T00:00:00Z", "grant access", True),
        ("a lease that expires later", "allow access", True),
    ],
)
def test_approved_success_needs_a_result(given, then, bad):
    state = plan("Accept unexpired leases. Refuse them after expiry.")
    state["slices"][0]["acceptance"] = [
        f"Given {given}, when checked, then {then}.",
        "Given a lease expired yesterday, when checked, then access is denied.",
    ]
    assert ("time" in failures(state)) is bad


@pytest.mark.parametrize(
    "case",
    [
        "Given a lease expires tomorrow, when checked after expiry, then grant access.",
        "Given a lease valid until 2031-04-02, when the clock is set to 2031-04-01, then grant access.",
        "Given an expired lease, when checked, then access is not denied.",
        "Given a lease with expiry yesterday, when checked, then do not reject it.",
    ],
)
def test_contradictions_block_independently_of_coverage(case):
    state = plan("Validate leases.")
    state["slices"][0]["acceptance"] = [case]
    assert "time" in failures(state)


@pytest.mark.parametrize("setup", ['date "2020-03-04", time "08:00"', "an event on 2020-03-04 at 08:00"])
def test_absolute_schedule_errors_identify_the_stale_date(setup):
    state = plan("Schedule events.")
    state["slices"][0]["acceptance"] = [f"Given {setup}, when confirmed, then store the event."]
    assert "2020-03-04" in failures(state)["time"]


def test_inclusive_boundary_only_when_approved():
    state = plan("Grant access at expiry. Deny access after expiry.")
    cases = state["slices"][0]["acceptance"] = [
        "Given a lease expires now, when checked, then grant access.",
        "Given a lease expired yesterday, when checked, then deny access.",
    ]
    assert "time" not in failures(state)
    cases[0] = cases[0].replace("grant", "deny")
    assert "time" in failures(state)


@pytest.mark.parametrize(
    "case,bad",
    [
        ("Given an expired permit, when presented, then reject the permit.", False),
        ("Given clock at 2028-04-05 at 11:00 and a slot starts 2028-04-05 at 12:00, when used, then allow.", False),
        ("Given clock at 2028-04-05 at 13:00 and a slot starts 2028-04-05 at 12:00, when used, then allow.", True),
        ("Given clock at 2028-04-05 and a note issued on 2020-04-05 at 08:00, when read, then show it.", False),
    ],
)
def test_context_of_time_and_denial(case, bad):
    state = plan("Validate entries.")
    state["slices"][0]["acceptance"] = [case]
    assert ("time" in failures(state)) is bad
