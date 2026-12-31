"""Deterministic responses for every agent, so the whole factory runs without keys or network.

The sample request uses fixtures/dog_groomer. Any other request gets rule-based answers built from
its own words, so quotes stay real even in mock mode.
"""

import json
import re
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from . import acceptance, temporal
from .authority import _CREDENTIAL, Grant, grants
from .settings import API_ROOT

Json = dict[str, Any]
SAMPLE_MARK = "uber for dog groomers"
VAGUE = {
    "deadline": ["soon", "asap", "quickly", "as fast as possible", "urgent"],
    "budget": ["not too expensive", "cheap", "affordable", "low cost", "low budget", "small budget"],
}


@lru_cache
def _fixture(name: str = "agents") -> Any:
    return json.loads((API_ROOT / f"fixtures/dog_groomer/{name}.json").read_text(encoding="utf-8"))


def is_sample(text: str) -> bool:
    return SAMPLE_MARK in text.casefold()


def respond(prompt: str, inputs: Json, sample: bool) -> Json:
    return _HANDLERS[prompt](inputs, sample)


def _has(text: str, words: list[str]) -> str | None:
    """First listed word found as a whole word or phrase (symbols match anywhere)."""
    for w in words:
        if re.search(rf"(?<!\w){re.escape(w)}(?!\w)" if w[0].isalnum() else re.escape(w), text, re.I):
            return w
    return None


def intake(i: Json, sample: bool) -> Json:
    if sample:
        return dict(_fixture()["intake"])
    text = i["text"]
    if _has(text, ["website", "web site", "landing page", "redesign", "homepage"]):
        kind, category, confidence = "website_redesign", "website redesign", 0.7
    elif _has(text, ["app", "ios", "android", "mobile"]):
        kind, category, confidence = "mobile_app", "mobile app", 0.65
    else:
        kind, category, confidence = "generic", "software project", 0.4
    return {"language": "en", "project_type": kind, "category": category, "confidence": confidence}


def extractor(i: Json, sample: bool) -> Json:
    if sample:
        return dict(_fixture()["extractor"])
    items = []
    for part in re.split(r"(?<=[.!?;])\s+|\n+", i["text"]):
        quote = part.strip(" \t-*•")
        if len(quote.split()) < 2 or re.match(r"(hi|hello|hey|dear|thanks|thank you|regards)\b", quote, re.I):
            continue
        limit = _has(quote, VAGUE["deadline"] + VAGUE["budget"] + ["budget", "deadline", "launch"])
        items.append({"text": quote.rstrip(".;!"), "quote": quote, "category": "constraint" if limit else "feature"})
    if not items and i["text"].strip():
        items = [{"text": i["text"].strip(), "quote": i["text"].strip(), "category": "feature"}]
    return {"requirements": items[:40], "glossary": []}


def gap_analyst(i: Json, sample: bool) -> Json:
    known = {g["area"] for g in i["existing"]}
    gaps = []
    for area in i["checklist"]:
        if area["id"] in known or (area["id"] != "core_edge_cases" and _has(i["text"], area["keywords"])):
            continue
        if area.get("when") and not _has(i["text"], area["when"]):
            continue
        vague = _has(i["text"], VAGUE.get(area["id"], []))
        recommendation = area.get("recommend", f"Review {area['title'].lower()} for {i['text'][:80]}.")
        if not sample and area["id"] == "content":
            recommendation = "Content staff edit the text using facts and photos supplied by your team."
        gaps.append(
            {
                "title": area["title"],
                "kind": "ambiguous" if vague else "missing",
                "why": f'"{vague}" can mean many things.' if vague else "The request does not say.",
                "area": area["id"],
                "blocking": True if vague else area["blocking"],
                "impact": area["impact"],
                "ask": area.get("ask", f"For {i['text'][:80]}, what should happen for {area['title'].lower()}?"),
                "recommend": recommendation,
            }
        )
    if sample:
        gaps += [g for g in _fixture()["gap_extra"] if g["area"] not in known]
    return {"gaps": gaps}


def griller(i: Json, sample: bool) -> Json:
    bank = _fixture()["griller"] if sample else {}
    asked = {e["area"] for e in i["log"]}
    open_areas = {g["area"] for g in i["gaps"]}
    answers = {e["area"]: e["answer"] for e in i["log"] if e.get("answer")}
    for gap in sorted(i["gaps"], key=lambda g: -g["impact"]):
        area = gap["area"]
        q = dict(bank.get(area, {}))
        deps = q.get("depends_on", [])
        if area in asked or any(d in open_areas and d not in asked for d in deps):
            continue
        for v in q.pop("variants", []):
            if v["contains"] in answers.get(v["area"], "").casefold():
                q.update({k: v[k] for k in ("text", "recommended", "evidence", "options")})
                break
        checklist: Json = next((a for a in i["checklist"] if a["id"] == area), {})
        base = {
            "text": gap["ask"] or f"What should we decide about: {gap['title']}?",
            "why": gap["why"],
            "recommended": gap["recommend"] or "Ask the client.",
            "evidence": "Common practice for this kind of project. The request does not say.",
            "options": checklist.get("options", []),
            "depends_on": [],
            "unlocks": [],
        }
        return {"question": {**base, **q, "gap_id": gap["id"]}}
    return {"question": None}


def _statement(title: str, answer: str) -> str:
    return f"{title.strip()}: {answer.strip().rstrip('.')}"


def integrator(i: Json, _: bool) -> Json:
    return {"items": [{"qid": a["qid"], "requirement": _statement(a["title"], a["answer"])} for a in i["answers"]]}


def query_planner(i: Json, sample: bool) -> Json:
    if sample:
        return dict(_fixture()["query_planner"])
    return {"queries": [i["job"]]}


def scout(i: Json, _: bool) -> Json:
    return {
        "competitors": [
            {
                "name": r["name"],
                "url": r["url"],
                "category": i["category"],
                "one_liner": r["snippet"],
                "job_fit_score": 4,
                "fit_reason": r["snippet"],
            }
            for r in i["results"][: i["max"]]
        ]
    }


def explorer(i: Json, _: bool) -> Json:
    page = _fixture("pages").get(i["url"], {})
    return {
        "features": page.get("features", []),
        "flow": page.get("flow", []),
        "flow_basis": page.get("flow_basis", "inferred"),
        "complaints": page.get("complaints", []),
    }


def synthesizer(i: Json, _: bool) -> Json:
    counts: dict[str, int] = {}
    for c in i["competitors"]:
        for f in c["features"]:
            counts[f] = counts.get(f, 0) + 1
    flows = [c["flow"] for c in i["competitors"] if c["flow"]]
    shared = [f for f, n in counts.items() if n > 1]
    return {
        "table_stakes": shared,
        "features": list(counts),
        "flow": max(flows, key=len) if flows else [],
        "summary": f"We studied {len(i['competitors'])} sample products. "
        f"{len(shared)} features appear in more than one.",
    }


def abstractor(i: Json, _: bool) -> Json:
    data = json.loads(json.dumps(_fixture()["abstractor"]))
    rid = next((r["id"] for r in i.get("requirements", [])), "R1")
    for need in data["needs"]:
        need.setdefault("requirement_id", rid)
    return dict(data)


def ideator(i: Json, sample: bool) -> Json:
    data = json.loads(json.dumps(_fixture()["ideator"]))
    rid = next((r["id"] for r in i.get("requirements", [])), "R1")
    for idea in data["ideas"]:
        idea.setdefault("requirement_id", rid)
        idea.setdefault("job_help", f"Supports {rid} directly.")
        if not sample:  # the mock ideas are about grooming, so mark them clearly for other requests
            idea["title"] = f"Sample idea: {idea['title']}"
    if not sample:
        data["hero_title"] = f"Sample idea: {data['hero_title']}"
    return dict(data)


def critic(i: Json, _: bool) -> Json:
    table = _fixture()["critic"]
    scores = []
    for idea in i["ideas"]:
        value, effort, fit, release, reason = table.get(
            idea["title"].removeprefix("Sample idea: "), [3, 3, 3, "v2", "Worth a second look later."]
        )
        scores.append(
            {
                "idea_id": idea["id"],
                "value": value,
                "effort": effort,
                "fit": fit,
                "release": release,
                "reason": reason,
                "helps_job": release != "Cut",
                "restates_requirement": False,
            }
        )
    return {"scores": scores}


def originality(i: Json, _: bool) -> Json:
    return {"look_alike_ids": []}


def merger(i: Json, _: bool) -> Json:
    groups: dict[str, list[Json]] = {}
    for g in i["gaps"]:
        groups.setdefault(g["area"] or g["id"], []).append(g)
    options = {a["id"]: a.get("options", []) for a in i["checklist"]}
    bank = _fixture()["griller"]
    return {
        "decisions": [
            {
                "id": f"D{n}",
                "title": gaps[0]["title"],
                "options": options.get(area) or bank.get(area, {}).get("options", []),
                "recommended": gaps[0]["recommend"],
                "gap_ids": [g["id"] for g in gaps],
            }
            for n, (area, gaps) in enumerate(groups.items(), 1)
        ]
    }


def question_strategist(i: Json, _: bool) -> Json:
    return {
        "questions": [
            {
                "text": d["ask"],
                "why": d["why"],
                "options": d["options"],
                "decision_id": d["id"],
            }
            for d in i["decisions"]
        ]
    }


def writer(i: Json, sample: bool) -> Json:
    if sample:
        return dict(_fixture()["writer"])
    features = [r["text"] for r in i["requirements"] if r["category"] == "feature"]
    first = features[0] if features else i["title"]
    return {
        "summary": f"This project covers {len(i['requirements'])} items from the request. The main one: {first}.",
        "goal": "Deliver the main item end to end, then add the rest in small steps.",
    }


def verifier(i: Json, _: bool) -> Json:
    failed = [c for c in i["checks"] if not c["passed"]]
    return {
        "passed": not failed,
        "issues": [{"step": c["step"], "message": f"{c['label']}. {c['detail']}".strip()} for c in failed],
    }


_UNSURE = re.compile(r"^(not sure|don'?t know|no idea|unsure|tbd|\?+|)\.?$", re.I)
_ACKNOWLEDGEMENT = re.compile(r"(?:we agree|agreed|yes|correct|ok(?:ay)?)[.!]?", re.I)


def answer_integrator(i: Json, _: bool) -> Json:
    return {
        "mappings": [
            {
                "question_id": a["question_id"],
                "requirement": _statement(a["title"], a["answer"]),
                "resolves": not _UNSURE.match(a["answer"].strip())
                and not (
                    a.get("gap_area") in {"core_lifecycle", "core_access"}
                    and _ACKNOWLEDGEMENT.fullmatch(a["answer"].strip())
                ),
            }
            for a in i["answers"]
        ],
        "scope_changed": False,
    }


def archivist(i: Json, _: bool) -> Json:
    n = len(i["changes"])
    return {"summary": f"{n} {'item' if n == 1 else 'items'} changed after the client's answers."}


def prd_composer(i: Json, sample: bool) -> Json:
    excluded = [e for e in i["excluded"]]
    if sample:
        return {**_fixture()["prd_composer"], "non_goals": excluded}
    features = [r["text"] for r in i["requirements"] if r["category"] == "feature"]
    return {
        "problem": f"The client needs: {features[0] if features else i['title']}.",
        "goals": features[:5] or [i["title"]],
        "non_goals": excluded,
        "users": ["Main user: named in the approved requirements"],
        "metrics": ["Share of users who finish the main task", "Time needed to finish the main task"],
    }


def _slice(n: int, title: str, goal: str, traces: list[str], **extra: Any) -> Json:
    return {
        "id": f"S{n}", "title": title, "goal": goal, "layers": ["ui", "api", "data"], "traces": traces,
        "depends_on": [] if n == 0 else ["S0"], "acceptance": [], "excludes": [], **extra,
    }  # fmt: skip


_VERDICTS = {"create": "appears", "edit": "is updated", "delete": "disappears", "cancel": "is cancelled",
             "withdraw": "is withdrawn"}  # fmt: skip
_WORKFLOW = {
    "book": r"books?", "order": r"orders?", "request": r"requests?", "submit": r"submits?", "view": r"views?",
    "confirm": r"confirms?", "publish": r"publish(?:es)?",
}  # fmt: skip
_WORKFLOW_OUTCOME = {
    "book": "the booking for the {resource} is recorded", "order": "the order for the {resource} is recorded",
    "request": "the request for the {resource} is recorded", "submit": "the submitted {resource} appears",
    "view": "the {resource} is displayed", "confirm": "the {resource} is marked confirmed",
    "publish": "the {resource} is visible to its audience",
}  # fmt: skip


def _article(noun: str) -> str:
    return f"{'an' if noun[:1] in 'aeiou' else 'a'} {noun}"


def _grant_cases(grant: Grant, *, protected: bool, prohibited: bool = False) -> list[str]:
    actor, operation, resource = grant.actor, grant.operation, grant.resource
    action = f"they {operation} the {resource}"
    denial = f"the request is denied and the {resource} stays unchanged"
    if prohibited:
        return [f"Given {_article(actor)} and a seeded {resource}, when {action}, then {denial}."]
    result = f"the {resource} {_VERDICTS[operation]}"
    if protected:
        credentials = set(re.findall(rf"\b(?:{_CREDENTIAL})\b", grant.policy))
        if len(credentials) == 1:
            credential = credentials.pop()
            yes = f"{_article(actor)} with a matching {credential} for the {resource}"
            no = f"{_article(actor)} with an invalid {credential}"
        else:
            yes = f"{_article(actor)} who owns the {resource}"
            no = f"another {actor}"
        return [f"Given {yes}, when {action}, then {result}.", f"Given {no}, when {action}, then {denial}."]
    if operation == "create":
        return [f"Given {_article(actor)} with valid details, when they create {_article(resource)}, then {result}."]
    return [f"Given {_article(actor)} and a seeded {resource}, when {action}, then {result}."]


def _mock_acceptance(reqs: list[Json]) -> dict[str, list[str]]:
    scopes = {r["id"]: acceptance.permitted_text(r["text"]) for r in reqs}
    approvals, managed, prohibited = acceptance.lifecycle_permissions(scopes)
    cases: dict[str, list[str]] = {}
    for r in reqs:
        rid, policy = r["id"], r["text"].casefold()
        allowed = approvals[rid] + managed[rid]
        examples = [
            case
            for grant in allowed
            for case in _grant_cases(
                grant,
                protected=grant.operation != "create"
                and (bool(acceptance._OWNER.search(grant.policy)) or r.get("area") == "core_access"),
            )
        ]
        examples.extend(case for g in prohibited[rid] for case in _grant_cases(g, protected=False, prohibited=True))
        if allowed:
            grant = allowed[0]
            for condition, preserved in acceptance._VALIDATION.findall(policy):
                unchanged = f" and the {preserved} stays intact" if preserved else ""
                examples.append(
                    f"Given {_article(grant.actor)} with {condition}, "
                    f"when they {grant.operation} the {grant.resource}, then the request is rejected{unchanged}."
                )
        # Offer a scheduled/expired fixture only when that outcome is already in the baseline.
        for position in sorted(temporal._required_examples(policy)):
            relation = {"future": "valid until tomorrow", "past": "expired yesterday",
                        "equal": "expiring now", "inclusive": "expiring now"}[position]  # fmt: skip
            outcome = "access is allowed" if position in {"future", "inclusive"} else "access is denied"
            examples.append(f"Given a record {relation}, when its validity is checked, then {outcome}.")
        if not examples:
            for grant in grants(scopes[rid], _WORKFLOW):
                result = _WORKFLOW_OUTCOME[grant.operation].format(resource=grant.resource)
                examples.append(
                    f"Given {_article(grant.actor)} with valid details, when they {grant.operation} "
                    f"the {grant.resource}, then {result}."
                )
        cases[rid] = list(dict.fromkeys(examples))
    return cases


def slicer(i: Json, sample: bool) -> Json:
    reqs = i["requirements"]
    features = [r for r in reqs if r["category"] == "feature" and not r.get("area") and not r.get("from_idea")]
    cases = {} if sample else _mock_acceptance(reqs)
    core = [r for r in features if cases.get(r["id"])][:1] or features[:1] or reqs[:1]
    core_ids = [r["id"] for r in core]
    slices: list[Json] = []
    used: set[str] = set()

    if sample:
        for f in _fixture()["slicer"]:
            areas = f["areas"]
            traces = [
                r["id"]
                for r in reqs
                if (r.get("area") and r.get("area") in areas)
                or ("constraint" in areas and r["category"] == "constraint")
                or any(len(a) > 12 and a in r["text"].casefold() for a in areas)
            ]
            if "core" in areas or (not traces and f.get("fallback_core")):
                traces = core_ids + [t for t in traces if t not in core_ids]
            if traces:
                extra = {k: f[k] for k in ("acceptance", "excludes", "layers", "mode", "tracer") if k in f}
                slices.append(_slice(len(slices), f["title"], f["goal"], traces, **extra))
                used |= set(traces)
    elif reqs:
        limits = [r["id"] for r in reqs if r["category"] == "constraint"]
        name = core[0]["text"][:70]
        primary = cases[core_ids[0]]
        happy_path = "Given a new user, when they follow the main path, then they reach a real result."
        slices.append(
            _slice(
                0,
                f"Walk one user through: {name}",
                "Prove the thinnest path through every layer.",
                core_ids + limits,
                tracer=True,
                acceptance=primary[:1] or [happy_path],
            )
        )
        used |= set(core_ids + limits)
        failure_path = "Given a step fails, when the user tries again, then nothing they entered is lost."
        slices.append(
            _slice(
                1,
                f"Handle errors and empty states: {name}",
                "The main path never leaves the user stuck.",
                core_ids,
                acceptance=primary[1:] or [failure_path],
            )
        )
    for r in reqs:
        if r["id"] not in used:
            name = r["text"].split(":")[0] if r.get("from_idea") else r["text"][:80]
            example = f"Given a user, when they use this, then it works as agreed: {r['text']}."
            slices.append(
                _slice(
                    len(slices),
                    name,
                    "One approved requirement, end to end.",
                    [r["id"]],
                    acceptance=cases.get(r["id"]) or [example],
                )
            )
    return {"slices": slices}


def handoff_qa(i: Json, _: bool) -> Json:
    failed = [c["label"] for c in i["checks"] if not c["passed"]]
    if failed:
        return {"comment": "Not ready yet. Fix these first: " + "; ".join(failed) + "."}
    waiting = [s["id"] for s in i["slices"] if s["mode"] == "needs_human"]
    note = f" {' and '.join(waiting)} need a person to decide something." if waiting else ""
    return {"comment": f"The backlog is ready. Start with S0, which proves the whole path.{note}"}


_HANDLERS: dict[str, Callable[[Json, bool], Json]] = {
    f.__name__: f
    for f in (
        intake, extractor, gap_analyst, griller, integrator, query_planner, scout, explorer, synthesizer,
        abstractor, ideator, critic, originality, merger, question_strategist, writer, verifier,
        answer_integrator, archivist, prd_composer, slicer, handoff_qa,
    )
}  # fmt: skip
