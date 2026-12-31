"""Approval and download policy for stored live handoffs."""

import copy
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from factory import api, rules, schemas
from tests.test_planning_integrity import plan


def reviewed():
    s = plan()
    s["baseline"].update(version=s["brief"]["version"], type="client_approved", approved_by="Client")
    s["brief"]["markdown"] = "# Reviewed brief"
    s["prd"]["markdown"] = "# Reviewed PRD"
    s["qa"].update(
        passed=True,
        checks=[{"passed": True}],
        implementation_issues=[],
        prd_issues=[],
        verified_brief=rules.artifact_digest(s),
        verified_final=rules.artifact_digest(s, final=True),
    )
    s["qa"]["handoff"] = rules.handoff_checks(s, 2) + [rules.implementation_check(s), rules.prd_check(s)]
    return s


def shorten(s):
    s["qa"]["handoff"] = [c for c in s["qa"]["handoff"] if c["id"] not in {"time", "ownership", "lifecycle"}]


def test_verified_receipt_is_bound_to_the_reviewed_checks_and_revision():
    s = reviewed()
    assert rules.verified_handoff(s, 2)
    shorten(s)
    assert rules.verified_handoff(s, 2)
    changed = copy.deepcopy(s)
    changed["slices"][0]["title"] = "Unreviewed"
    assert not rules.verified_handoff(changed, 2)
    s["qa"]["handoff"][0]["detail"] = "Edited"
    assert not rules.verified_handoff(s, 2)


def test_finished_legacy_archive_uses_its_stored_verdict_and_status(monkeypatch):
    state = reviewed()
    shorten(state)
    assert not rules.verified_handoff(state, 2)
    run = SimpleNamespace(status="completed")
    monkeypatch.setattr(api, "_project_run_state", lambda _: (run, state))
    request = schemas.ExportRequest(what="state", format="json")
    response = api.export("test", request)
    assert response.headers["X-Handoff-Status"] == "archived"
    assert 'filename="state-archived.json"' in response.headers["Content-Disposition"]
    run.status = "waiting"
    with pytest.raises(HTTPException) as failed:
        api.export("test", request)
    assert failed.value.status_code == 409
    run.status = "completed"
    state["slices"][0]["title"] = "Changed after review"
    with pytest.raises(HTTPException) as failed:
        api.export("test", request)
    assert failed.value.status_code == 409
