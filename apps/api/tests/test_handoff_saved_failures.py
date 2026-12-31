from copy import deepcopy
from unittest.mock import Mock

import pytest

from factory import rules, schemas, stations
from tests.test_planning_integrity import failures, item, plan


@pytest.mark.parametrize(
    "policy,action,result",
    [
        (
            "Archivists can add exhibits.",
            'the archivist adds exhibit "E1" titled "Water" with 3 items',
            'the exhibit record is persisted with exhibit ID "E1", title "Water", and total items 3',
        ),
        (
            "Archivists can edit exhibit details.",
            'the archivist edits exhibit "E1" title to "Ice"',
            'the exhibit record is persisted with title "Ice"',
        ),
        (
            "Archivists can remove exhibits.",
            'the archivist removes exhibit "E1"',
            'exhibit "E1" is deleted and no longer appears in search results',
        ),
    ],
)
def test_concrete_operation_examples(policy, action, result):
    s = plan(policy)
    before = 'Given a seeded exhibit "E1" and an authenticated archivist session.'
    for when, then, valid in (
        (action, result, True),
        (action.replace("archivist", "visitor"), result, False),
        (action.replace("exhibit", "account", 1), result, False),
        (action, 'the account is persisted with title "Ice"', False),
        (action, "the result is shown", False),
        (action + " and deletes an account", result, False),
        (action, result + " but the change is rolled back", False),
    ):
        s["slices"][0]["acceptance"] = [f"{before} When {when}. Then {then}."]
        assert ("lifecycle" not in failures(s)) is valid


def test_passive_restriction_needs_negative_test_on_same_resource():
    s = plan("Archivists supply and maintain exhibit records; donor records are imported and not edited by archivists.")
    allowed = (
        'Given an authenticated archivist session and a seeded exhibit "E1". '
        'When the archivist edits exhibit "E1" title to "Ice". Then the exhibit record is persisted with title "Ice".'
    )
    denied = (
        'Given an authenticated archivist session and a seeded donor record "D1". '
        'When the archivist attempts to edit donor record "D1". '
        'Then the request is denied and donor record "D1" stays unchanged.'
    )
    for negative in (
        "",
        denied.replace('donor record "D1" stays unchanged', "the exhibit stays unchanged"),
        denied.replace("attempts to edit", "views"),
        denied.replace("archivist", "donor"),
    ):
        s["slices"][0]["acceptance"] = [case for case in (allowed, negative) if case]
        assert "lifecycle" in failures(s)
    s["slices"][0]["acceptance"] = [allowed, denied]
    assert "lifecycle" not in failures(s)


def test_conditional_prohibition_is_bound_to_the_fixture():
    s = plan("Archivists may remove exhibits but may not remove an exhibit while it has active loans.")
    safe = (
        'Given an authenticated archivist session and exhibit "E1" with no active loans. '
        'When the archivist removes exhibit "E1". Then exhibit "E1" is deleted.'
    )
    denied = (
        'Given an authenticated archivist session and exhibit "E1" with an active loan. '
        'When the archivist attempts to remove exhibit "E1". '
        'Then removal is blocked, exhibit "E1" is not deleted, and the active loan remains unchanged.'
    )
    s["slices"][0]["acceptance"] = [safe, denied]
    assert "lifecycle" not in failures(s)
    for invalid in (
        denied.replace("with an active loan", "with no active loans"),
        denied.replace("is not deleted", "is deleted"),
        denied.replace('and exhibit "E1" with an active loan', 'and exhibit "E2" with an active loan'),
    ):
        s["slices"][0]["acceptance"] = [safe, invalid]
        assert "lifecycle" in failures(s)


def test_overdue_flag_requires_the_actual_boundary_without_denial():
    s = plan("An inspection becomes overdue two days after its due date.")
    template = (
        'Given clock fixed at 2031-04-{day}T09:00 UTC and inspection "I1" with due date 2031-04-02. '
        'When the supervisor views overdue inspections. Then inspection "I1" {result}.'
    )
    before = template.format(day="03", result="does not appear in the overdue inspections list")
    at = template.format(day="04", result="appears in the overdue inspections list")
    after = template.format(day="05", result="appears in the overdue inspections list")
    s["slices"][0]["acceptance"] = [before, at]
    assert "time" not in failures(s)
    for examples in (
        [before, after],
        [before, at.replace("appears", "does not appear")],
        [before, at.replace('inspection "I1" appears', "the request is denied and another inspection appears")],
    ):
        s["slices"][0]["acceptance"] = examples
        assert "time" in failures(s)


def test_deadline_denial_wording_is_bound_to_attempt_and_unchanged_state():
    s = plan("Prevent registrations after the published deadline.")
    s["slices"][0]["acceptance"] = [
        'Given clock fixed at 2031-04-05T09:00 UTC and event "E1" deadline 2031-04-04T09:00 UTC. '
        'When student attempts to register for event "E1". '
        'Then the message says "Registration deadline has passed" and no registration is created.'
    ]
    assert "time" not in failures(s)
    s["slices"][0]["acceptance"] = [
        'Given clock fixed at 2031-04-05T09:00 UTC and event "E1" deadline 2031-04-04T09:00 UTC. '
        'When student views event "E1". '
        'Then the message says "Registration deadline has passed" and no registration is created.'
    ]
    assert "time" in failures(s)


def test_unrelated_event_and_historical_record_dates_are_not_expiry_checks():
    s = plan("Organizers create events with a date and a published registration deadline.")
    s["slices"][0]["acceptance"] = [
        "Given clock fixed at 2031-04-05T09:00 UTC. "
        'When organizer creates event "E1" with event date 2031-04-10 and deadline 2031-04-09T09:00 UTC. '
        'Then event "E1" is created with both dates.'
    ]
    assert "time" not in failures(s)
    s["slices"][0]["acceptance"] = [
        'Given event "E1" has a registration recorded at 2031-04-01T09:00 UTC. '
        "When organizer views registered students. Then the list shows the registration time."
    ]
    assert "time" not in failures(s)


def test_registered_resource_condition_requires_the_matching_denial():
    s = plan("Organizers may edit event details but may not remove an event that has registrations.")
    s["slices"][0]["acceptance"] = [
        'Given event "E1" has registrations. When organizer removes event "E1". '
        'Then deletion is denied and event "E1" remains unchanged.',
        'Given event "E1" has no registrations. When organizer edits event "E1". Then event "E1" is updated.',
    ]
    assert "lifecycle" not in failures(s)
    s["slices"][0]["acceptance"] = [
        'Given event "E1" has no registrations. When organizer removes event "E1". '
        'Then deletion is denied and event "E1" remains unchanged.'
    ]
    assert "lifecycle" in failures(s)


def test_ownership_requires_matching_actor_denial_and_unchanged_registration():
    s = plan("Students can cancel their own registration before the deadline.")
    s["slices"][0]["acceptance"] = [
        "Given student owns registration. When student cancels their own registration. Then registration is cancelled."
    ]
    assert "ownership" in failures(s)
    s["slices"][0]["acceptance"].append(
        "Given student S1 with college ID s123 and another student S2 with college ID s999 owns registration R2. "
        "When student cancels registration R2. Then the request is denied and registration R2 remains unchanged."
    )
    assert "ownership" not in failures(s)


def test_repair_finding_targets_include_slice_and_requirement_references():
    slices = [
        item("S0", "R3", "Given a registration, when read, then show it."),
        {**item("S1", "R14", "Given an event, when edited, then show it."), "traces": ["R4", "R14"]},
    ]
    assert stations._finding_targets("S0 and R14 show an approved operation", slices) == {"S0", "S1"}


def test_live_preflight_accumulates_repairs_before_independent_review(monkeypatch):
    s = plan("Archivists edit exhibits; donor records are not edited by archivists.")
    keep = "Given a seeded exhibition, when opened, then show its location."
    s["slices"].append({**item("S1", "A", keep), "depends_on": ["S0"]})
    first = s["slices"][0]
    edit = "Given an archivist and a seeded exhibit, when they edit the exhibit, then its new title persists."
    deny = (
        "Given an archivist and a seeded donor record, when they attempt to edit the donor record, "
        "then the request is denied and the donor record remains unchanged."
    )
    original = deepcopy(s)
    review = schemas.ImplementationReview(comment="Reviewed", issues=[], prd_issues=[])
    ask = Mock(
        side_effect=[
            schemas.SliceRepairOut(slices=[{**first, "acceptance": [edit]}]),
            schemas.SliceRepairOut(slices=[{**first, "acceptance": [deny]}]),
            review,
        ]
    )
    monkeypatch.setattr(stations, "ask", ask)
    for _ in range(2):
        stations.s24_handoff_qa(s, None)
        assert not rules.backlog_exportable(s)
        stations.s23_slicer(s, None)
    assert s["slices"][0]["acceptance"] == [*original["slices"][0]["acceptance"], edit, deny]
    assert s["slices"][1] == original["slices"][1]
    assert rules.artifact_digest(s) == rules.artifact_digest(original)
    stations.s24_handoff_qa(s, None)
    assert rules.backlog_exportable(s)
    assert [call.args[1] for call in ask.call_args_list] == ["slice_repair", "slice_repair", "implementation_review"]


def test_quality_slice_needs_workflow_fixture_and_preserves_dependency(monkeypatch):
    s = plan("Visitors search the exhibition catalogue.")
    s["requirements"].append(stations.requirement("B", "The interface should be mobile-friendly.", "approved_scope"))
    s["baseline"]["requirement_ids"].append("B")
    mobile = "Given the catalogue screen is open, when the visitor searches, then show matches without scrolling."
    s["slices"].append(
        {
            **item("S1", "B", mobile),
            "layers": ["ui", "api", "data"],
        }
    )
    assert "vertical" in failures(s)
    s["slices"][1]["depends_on"] = ["S0"]
    assert "vertical" not in failures(s)
    original = deepcopy(s["slices"])
    s["qa"]["feedback"] = {"23": ["S1 check a small viewport"]}
    revised = (
        'Given a seeded exhibit "E1" and a 320px viewport, when the visitor searches for "Ice", '
        "then show its title without horizontal scrolling."
    )
    ask = Mock(return_value=schemas.SliceRepairOut(slices=[{"id": "S1", "acceptance": [revised]}]))
    monkeypatch.setattr(stations, "ask", ask)
    stations.s23_slicer(s, None)
    assert s["slices"][0] == original[0]
    assert s["slices"][1]["depends_on"] == ["S0"]
    assert s["slices"][1]["acceptance"] == [mobile, revised]
    assert not failures(s)


def test_unchanged_patch_stops_without_spending_another_review(monkeypatch):
    from factory import graph

    s = plan("Archivists may edit exhibits.")
    ask = Mock(return_value=schemas.SliceRepairOut())
    monkeypatch.setattr(stations, "ask", ask)
    stations.s24_handoff_qa(s, None)
    before = deepcopy(s["slices"])
    stations.s23_slicer(s, None)
    stations.s24_handoff_qa(s, None)
    assert s["slices"] == before
    assert ask.call_count == 1 and ask.call_args.args[1] == "slice_repair"
    assert graph.after_handoff({"s": s}) == "gate4_open"
    assert not rules.backlog_exportable(s)


def test_untouched_named_review_finding_blocks_re_review(monkeypatch):
    s = plan()
    s["slices"].append(item("S1", "A", "Given a seeded article, when opened, then show its author."))
    s["qa"]["feedback"] = {"23": ["S1 add a language selection case", "S0 show a heading"]}
    s["qa"]["implementation_issues"] = ["S1 add a language selection case"]
    ask = Mock(
        return_value=schemas.SliceRepairOut(
            slices=[
                {"id": "S0", "acceptance": ["Given a seeded article, when opened, then show its heading."]},
            ]
        )
    )
    monkeypatch.setattr(stations, "ask", ask)
    stations.s23_slicer(s, None)
    stations.s24_handoff_qa(s, None)
    assert ask.call_count == 1
    assert not rules.backlog_exportable(s)
    assert s["qa"]["unaddressed_backlog_review"] == ["S1 add a language selection case"]


@pytest.mark.parametrize("limit", [0, 1, 2])
def test_slicer_recovers_at_its_checkpoint_with_bounded_attempts(monkeypatch, limit):
    from factory import graph
    from factory.llm import GenerationDeadline
    from factory.settings import get_settings

    s = plan("Archivists may edit exhibits.")
    before = deepcopy(s)
    example = "Given an archivist, when they edit an exhibit, then the exhibit is updated."
    patch = schemas.SliceRepairOut(slices=[{"id": "S0", "acceptance": [example]}])

    def ask(state, _prompt, _schema, _data):
        assert state["slices"] == before["slices"]
        state["meta"]["usage"]["tokens"] += 7
        if state["meta"]["usage"]["tokens"] == 7:
            raise GenerationDeadline()
        return patch

    monkeypatch.setattr(get_settings(), "max_retries", limit)
    monkeypatch.setattr(stations, "ask", Mock(side_effect=ask))
    monkeypatch.setattr(graph, "_begin", lambda *_a, **_kw: 0)
    monkeypatch.setattr(graph, "_finish", Mock())
    monkeypatch.setattr(graph, "Emitter", Mock())
    monkeypatch.setattr(graph, "trace", Mock(get=lambda: {"visit": "1"}))
    if limit:
        revised = graph.station(23)({"s": s}, {"configurable": {"thread_id": "offline"}})["s"]
        assert revised["slices"][0]["acceptance"][-1] == example
        assert revised["meta"]["usage"]["tokens"] == 14
        assert rules.artifact_digest(revised) == rules.artifact_digest(before)
    else:
        with pytest.raises(graph.StationFailure, match="recovery exhausted") as caught:
            graph.station(23)({"s": s}, {"configurable": {"thread_id": "offline"}})
        assert caught.value.attempt["handoff_usage"]["tokens"] == 7
    assert s == before


def test_read_scope_requires_cross_identity_denial_and_no_disclosure():
    s = plan("Artists can only view their own submission records.")
    allowed = "Given an artist with ID A1, when the artist views submission records for ID A1, then show the records."
    denied = (
        'Given an authenticated artist session with ID "A1". When the artist requests submission records for ID "A2". '
        "Then the API returns an access-denied error and no submission records are returned."
    )
    for case in ("", denied.replace('"A2"', '"A1"'), denied.replace(" and no submission records are returned", "")):
        s["slices"][0]["acceptance"] = [*filter(None, (allowed, case))]
        assert "ownership" in failures(s)
    s["slices"][0]["acceptance"] = [allowed, denied]
    assert not failures(s)


def test_unavailable_resource_denial_requires_the_operation_and_no_created_record():
    s = plan("Visitors can reserve rooms. Prevent unavailable rooms from being reserved.")
    fixture = 'Given a seeded room "R1" with 0 available places and a visitor.'
    denied = (
        f'{fixture} When the visitor attempts to reserve room "R1". '
        "Then an unavailable message is displayed and no reservation record is created."
    )
    for case in ("", denied.replace("reserve room", "reserve desk"), denied.replace("no reservation", "a reservation")):
        s["slices"][0]["acceptance"] = [case] if case else []
        assert "lifecycle" in failures(s)
    s["slices"][0]["acceptance"] = [denied]
    assert not failures(s)


def test_slicer_stops_at_overall_wall_budget_before_another_attempt(monkeypatch):
    from types import SimpleNamespace

    from factory import graph
    from factory.llm import GenerationDeadline
    from factory.settings import get_settings

    s = plan("Archivists may edit exhibits.")
    started = 100.0
    clock = SimpleNamespace(monotonic=lambda: started)
    monkeypatch.setattr(graph, "time", clock)

    def ask(*_args):
        nonlocal started
        started += 361
        raise GenerationDeadline()

    provider = Mock(side_effect=ask)
    monkeypatch.setattr(get_settings(), "max_retries", 2)
    monkeypatch.setattr(stations, "ask", provider)
    monkeypatch.setattr(graph, "_begin", lambda *_a, **_kw: 0)
    monkeypatch.setattr(graph, "Emitter", Mock())
    monkeypatch.setattr(graph, "trace", Mock(get=lambda: {"visit": "1"}))
    with pytest.raises(graph.StationFailure, match="time budget reached"):
        graph.station(23)({"s": s}, {"configurable": {"thread_id": "offline"}})
    assert provider.call_count == 1


def test_patch_cannot_trade_away_existing_evidence_under_the_same_failed_check(monkeypatch):
    s = plan("Archivists can create and edit exhibits; donor records are not edited by archivists.")
    add = "Given an archivist, when they add an exhibit, then the exhibit appears."
    edit = "Given an archivist, when they edit an exhibit, then its new title persists."
    s["slices"][0]["acceptance"] = [add]
    ask = Mock(
        return_value=schemas.SliceRepairOut(
            slices=[{"id": "S0", "acceptance": [edit]}],
            remove_acceptance={"S0": [add]},
        )
    )
    monkeypatch.setattr(stations, "ask", ask)
    stations.s23_slicer(s, None)
    assert s["slices"][0]["acceptance"] == [add]
    assert "new failures" in s["qa"]["repair_stall"]
    assert "show archivist create exhibit" in s["qa"]["repair_stall"]


def test_deterministic_reordering_needs_no_repair_generation(monkeypatch):
    s = plan()
    source = item("S1", "A", "Given a seeded article, when opened, then show its author.")
    downstream = {
        **item("S2", "A", "Given a seeded article, when bookmarked, then it appears under bookmarks."),
        "depends_on": ["S1"],
    }
    s["slices"].extend([downstream, source])
    assert "tracer" in failures(s)
    ask = Mock(return_value=schemas.ImplementationReview(comment="Reviewed", issues=[], prd_issues=[]))
    monkeypatch.setattr(stations, "ask", ask)
    stations.s23_slicer(s, None)
    assert s["slices"][1:] == [source, downstream]
    assert not failures(s) and not s["qa"].get("repair_stall")
    stations.s24_handoff_qa(s, None)
    assert rules.backlog_exportable(s)
    assert ask.call_count == 1 and ask.call_args.args[1] == "implementation_review"


def test_exact_duplicate_review_finding_needs_no_repair_generation(monkeypatch):
    s = plan()
    cases = s["slices"][0]["acceptance"]
    cases.append(cases[0])
    s["qa"]["implementation_issues"] = ["S0 has a duplicate acceptance criterion"]
    ask = Mock(return_value=schemas.ImplementationReview(comment="Reviewed", issues=[], prd_issues=[]))
    monkeypatch.setattr(stations, "ask", ask)
    stations.s23_slicer(s, None)
    assert s["slices"][0]["acceptance"] == cases[:1]
    assert not s["qa"].get("repair_stall")
    stations.s24_handoff_qa(s, None)
    assert rules.backlog_exportable(s)
    assert ask.call_count == 1 and ask.call_args.args[1] == "implementation_review"
    assert ask.call_args.args[3]["previous_findings"] == ["S0 has a duplicate acceptance criterion"]
