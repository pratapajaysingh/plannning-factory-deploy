"""Human gates: what each one shows, and what counts as a valid answer."""

from typing import Any

from pydantic import BaseModel, Field, ValidationError

from . import rules, schemas
from .settings import get_settings, get_thresholds

State = dict[str, Any]


class GateError(ValueError):
    """The answer to a gate is not acceptable. The message is shown to the user."""


class Competitor(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(pattern=r"^https?://[^\s]+$", max_length=500)
    category: str = Field("", max_length=120)
    one_liner: str = Field("", max_length=400)


def baseline_errors(s: State) -> list[str]:
    errors = []
    if not s["qa"]["passed"] or s["qa"].get("archived_revision") != rules.artifact_digest(s):
        errors.append("The client revision has changed or needs verification.")
    if rules.unlinked_internal(s) or rules.ungrounded(s) or rules.misplaced_reference(s):
        errors.append("Resolve missing authority or evidence before baseline approval.")
    if s["research"]["stale"]:
        errors.append("Refresh stale research before approval.")
    return errors


def payload_for(name: str, s: State) -> dict[str, Any]:
    if name == "grill":
        warn = len(s["grill"]["log"]) >= get_thresholds()["grill"]["soft_warning_at"]
        return {"question": s["grill"]["current"], "asked": len(s["grill"]["log"]), "warning": warn}
    if name == "gate1":
        return {"candidates": s["research"]["candidates"], **get_thresholds()["competitors"]}
    if name == "originality":
        return {"problems": s["innovation"]["originality_report"]["problems"]}
    if name == "gate2":
        return {
            "markdown": s["brief"]["markdown"], "version": s["brief"]["version"], "questions": s["questions"],
            "checks": s["qa"]["checks"], "issues": s["qa"]["issues"], "escalated": not s["qa"]["passed"],
        }  # fmt: skip
    if name == "client":
        return {"round": len(s["client_rounds"]) + 1, "questions": len(s["questions"])}
    if name == "gate3":
        reqs = s["requirements"]
        blockers = rules.blocking_gaps(s)
        return {
            "confirmed": [r for r in reqs if r["status"] in rules.CONFIRMED],
            "assumptions": [r for r in reqs if r["status"] in ("assumed", "proposed")],
            "open": [g for g in rules.open_gaps(s) if not g["blocking"]],
            "blockers": blockers,
            "errors": baseline_errors(s),
            "escalated": bool(blockers),
            "version": s["brief"]["version"],
        }
    if name == "gate4":
        checks = s["qa"]["handoff"]
        return {
            "slices": s["slices"], "checks": checks, "comment": s["qa"]["handoff_comment"],
            "escalated": not all(c["passed"] for c in checks),
        }  # fmt: skip
    raise KeyError(name)


def _require(condition: Any, message: str) -> None:
    if not condition:
        raise GateError(message)


def validate(name: str, data: dict[str, Any], s: State) -> dict[str, Any]:
    """Return the cleaned resolution, or raise GateError."""
    try:
        return _VALIDATORS[name](data, s)
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(p) for p in first["loc"])
        raise GateError(f"{field}: {first['msg']}") from exc


def _grill(data: dict[str, Any], s: State) -> dict[str, Any]:
    a = schemas.GrillAnswer.model_validate(data)
    _require(s["grill"]["current"] and a.qid == s["grill"]["current"]["qid"], "This question was already answered.")
    _require(a.action != "answer" or (a.answer or "").strip(), "Write an answer first.")
    return a.model_dump()


def _gate1(data: dict[str, Any], s: State) -> dict[str, Any]:
    lim = get_thresholds()["competitors"]
    items = [Competitor.model_validate(c) for c in data.get("competitors", [])]
    _require(lim["min"] <= len(items) <= lim["max"], f"Choose {lim['min']} to {lim['max']} competitors.")
    _require(len({c.url for c in items}) == len(items), "The same address appears twice.")
    candidates = {c["url"]: c for c in s["research"]["candidates"]}
    approved = []
    for item in items:
        source = candidates.get(item.url, {})
        fields = ("fit_reason", "job_fit_score", "discovery_title", "discovery_snippet")
        approved.append(
            {
                **item.model_dump(),
                **{k: source[k] for k in fields if k in source},
                "selection_source": "search" if source else "manual",
            }
        )
    return {"action": "approve", "competitors": approved}


def _originality(data: dict[str, Any], s: State) -> dict[str, Any]:
    _require(data.get("action") == "drop", "Remove the flagged ideas to continue.")
    return {"action": "drop"}


def _gate2(data: dict[str, Any], s: State) -> dict[str, Any]:
    if get_settings().judge_mode:
        _require(not data.get("override"), "Overrides are disabled.")
    if data.get("action") == "send_back":
        _require(data.get("step") in (15, 16, 17), "Choose which station to send it back to.")
        return {"action": "send_back", "step": data["step"], "note": str(data.get("note", ""))[:2000]}
    _require(data.get("action") == "approve", "Choose to approve or send back.")
    submitted = data.get("questions", s["questions"])
    if not isinstance(submitted, list):
        raise GateError("Submit the verified question list.")
    questions = [schemas.Question.model_validate(q).model_dump() for q in submitted]
    known = {q["id"]: q for q in s["questions"]}
    _require(all(q["id"] in known for q in questions), "Unknown question.")
    _require(all(q["text"].strip() for q in questions), "A question is empty.")
    for q in questions:  # links are ours, the browser may only change wording and order
        q.update(gap_id=known[q["id"]]["gap_id"], decision_id=known[q["id"]]["decision_id"])
    qa = s["qa"]
    prior_question_check: dict[str, Any] = next((c for c in qa["checks"] if c["id"] == "questions"), {})
    legacy = prior_question_check.get("label", "").endswith(" unique questions, each linked")
    # A paused, already verified legacy review can approve its original packet.
    problems = rules.question_problems(questions, s, 0, len(questions) if legacy else None)
    _require(not problems, "Questions: " + "; ".join(problems) + ".")
    markdown = str(data.get("markdown", s["brief"]["markdown"]))
    _require(not data.get("override"), "Overrides are disabled for brief review.")
    _require(
        markdown == s["brief"]["markdown"] and questions == s["questions"],
        "Send edits back for verification before approval.",
    )
    checks = rules.package_checks(s, 0, None, get_settings().max_retries)
    if legacy:
        checks = [prior_question_check if c["id"] == "questions" else c for c in checks]
    _require(
        checks
        and all(c["passed"] for c in checks)
        and checks == qa["checks"]
        and qa["passed"]
        and not qa["issues"]
        and not qa.get("next")
        and qa.get("verified_brief") == rules.artifact_digest(s),
        "Verify this version first.",
    )
    return {
        "action": "approve",
        "questions": questions,
        "markdown": markdown,
        "override": False,
    }


def _client(data: dict[str, Any], s: State) -> dict[str, Any]:
    a = schemas.ClientAnswers.model_validate(data)
    _require(a.round == len(s["client_rounds"]) + 1, "These questions were already answered.")
    known = {q["id"] for q in s["questions"]}
    _require(all(x.question_id in known for x in a.answers), "Unknown question.")
    ids = [x.question_id for x in a.answers]
    _require(len(ids) == len(set(ids)), "A question was answered twice.")
    ideas = {i["id"] for i in rules.pending_ideas(s)}
    _require(all(x.idea_id in ideas for x in a.idea_decisions), "Unknown idea.")
    return a.model_dump()


def _gate3(data: dict[str, Any], s: State) -> dict[str, Any]:
    action = data.get("action")
    _require(action in ("client_approved", "provisional"), "Choose who approved the baseline.")
    who = str(data.get("approver", "")).strip()[:120]
    _require(who, "Enter the name of the person who approved it.")
    named = [str(a).strip()[:400] for a in data.get("assumptions", []) if str(a).strip()]
    if get_settings().judge_mode:
        _require(
            not any(g["kind"] == "conflicting" or g["area"] == "feasibility" for g in rules.open_gaps(s)),
            "Resolve conflicting or infeasible requirements first.",
        )
    errors = baseline_errors(s)
    _require(not errors, " ".join(errors))
    blockers = rules.blocking_gaps(s)
    if action == "client_approved":
        _require(not blockers, "Blocking gaps are still open. Use a provisional baseline and name the assumptions.")
    else:
        _require(named, "A provisional baseline needs at least one named assumption.")
    usable = [
        r for r in s["requirements"]
        if r["status"] in ("client_confirmed", "approved_scope")
        or (r["status"] == "internally_confirmed" and r["id"] not in rules.unlinked_internal(s))
    ]  # fmt: skip
    _require(usable, "Nothing is confirmed yet, so there is no scope to approve.")
    return {"action": action, "approver": who, "assumptions": named}


def _gate4(data: dict[str, Any], s: State) -> dict[str, Any]:
    _require(data.get("action") in ("approve", "request_changes"), "Choose to approve or request changes.")
    note = str(data.get("note", "")).strip()[:2000]
    _require(data["action"] == "approve" or note, "Say what should change.")
    if get_settings().judge_mode or s["meta"]["llm_mode"] == "live":
        _require(not data.get("override"), "Overrides are disabled.")
        if data["action"] == "approve":
            _require(rules.verified_handoff(s, get_thresholds()["slices"]["min_layers"]), "Verify handoff first.")
    failed = any(not c["passed"] for c in s["qa"]["handoff"])
    override = data.get("override") is True
    approver = str(data.get("approver", "")).strip()[:120]
    if data["action"] == "approve" and failed:
        _require(override, "Checks failed. Tick the override box to approve anyway.")
        _require(approver, "Enter the name of the person overriding the failed check.")
        _require(note, "Enter a reason for overriding the failed check.")
    return {
        "action": data["action"],
        "note": note,
        "override": bool(data["action"] == "approve" and failed and override),
        "approver": approver,
    }


_VALIDATORS = {
    "grill": _grill, "gate1": _gate1, "originality": _originality, "gate2": _gate2,
    "client": _client, "gate3": _gate3, "gate4": _gate4,
}  # fmt: skip
