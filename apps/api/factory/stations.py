"""The 24 stations. Each takes the shared state, changes it, and returns a one-line summary."""

import copy
import hashlib
import json
import re
from collections.abc import Callable
from typing import Any
from urllib.parse import urlparse

from pydantic import ValidationError

from . import acceptance, originality, render, rules, schemas
from .db import now
from .diagnostics import classify, report
from .events import Emitter
from .llm import InvalidModelOutput, RecoverableError, ServiceUnavailable, ask
from .mock import is_sample
from .providers import TavilySearch, browser_provider, clean_untrusted, search_provider
from .rules import add_requirement, next_id, open_gaps
from .settings import get_checklist, get_settings, get_thresholds

State = dict[str, Any]
StationFn = Callable[[State, Emitter], str]


def plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def source_text(s: State) -> str:
    return "\n".join(
        d["text"]
        if d["id"] == "request"
        else "\n".join(line for line in d["text"].splitlines() if clean_untrusted(line))
        for d in s["source"]["documents"]
    )


def requirement(rid: str, text: str, status: str, **extra: Any) -> dict[str, Any]:
    return schemas.Requirement(id=rid, text=text, status=status, **extra).model_dump()  # type: ignore[arg-type]


def slim(reqs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    keys = ("id", "text", "status", "category", "area", "from_idea", "from_gap", "grill_ref", "has_authority")
    return [
        {k: r[k] for k in keys if r.get(k) not in (None, "", [], {}) and (k != "has_authority" or r.get("grill_ref"))}
        for r in reqs
    ]


# ---------- Mailroom ----------


def efficient(s: State) -> bool:
    return bool(s["meta"].get("efficient") and s["meta"]["llm_mode"] == "live")


def s1_intake(s: State, em: Emitter) -> str:
    for doc in s["source"]["documents"]:
        doc["text"] = re.sub(r"[ \t]+", " ", doc["text"].replace("\r\n", "\n").replace("\x00", "")).strip()
    text = source_text(s)
    s["meta"]["sample"] = is_sample(text)
    if efficient(s):
        combined = ask(s, "intake_extract", schemas.IntakeExtractOut, {"text": text})
        s["meta"].update(combined.model_dump(exclude={"requirements", "glossary"}))
        s["source"]["pending_extraction"] = combined.model_dump(include={"requirements", "glossary"})
    else:
        out = ask(s, "intake", schemas.IntakeOut, {"text": text})
        s["meta"].update(out.model_dump())
    return f"Read {plural(len(text.split()), 'word')}. Project type: {s['meta']['project_type'].replace('_', ' ')}."


def s2_extractor(s: State, em: Emitter) -> str:
    text = source_text(s)
    cached = s["source"].pop("pending_extraction", None)
    if cached is not None:
        out = schemas.ExtractOut.model_validate(cached)
    else:
        out = ask(s, "extractor", schemas.ExtractOut, {"text": text, "language": s["meta"]["language"]})
    for item in out.requirements:
        rid = next_id(s["requirements"], "R")
        doc = next(
            (d["id"] for d in s["source"]["documents"] if item.quote and rules.quote_in_source(s, item.quote, d["id"])),
            None,
        )
        if doc and item.quote:
            evidence = [{"quote": item.quote, "source_id": doc}]
            add_requirement(
                s, requirement(rid, item.text, "client_confirmed", category=item.category, evidence=evidence)
            )
            s["source"]["map"].append({"requirement": rid, "source": doc, "quote": item.quote})
        else:  # no quote, no requirement
            note = "The quote was not found in the request." if item.quote else None
            add_requirement(s, requirement(rid, item.text, "assumed", category=item.category, note=note))
    if "fake_quote" in s["meta"]["options"].get("inject", []):
        fake = requirement(
            next_id(s["requirements"], "R"), "Customers can pay with crypto", "client_confirmed",
            evidence=[{"quote": "We must accept crypto payments", "source_id": "request"}],
        )  # fmt: skip
        s["requirements"].append(fake)  # bypasses add_requirement on purpose, to prove station 18 catches it
    s["glossary"] = [g.model_dump() for g in out.glossary]
    confirmed = sum(r["status"] == "client_confirmed" for r in s["requirements"])
    assumed = len(s["requirements"]) - confirmed
    return f"Found {plural(confirmed, 'client requirement')} and {plural(assumed, 'assumption')}."


# ---------- Grill Room ----------


def _coverage(s: State) -> list[dict[str, Any]]:
    checklist = get_checklist(s["meta"]["project_type"])
    if s["meta"]["llm_mode"] == "mock":
        return checklist
    return [{k: a[k] for k in ("id", "title", "impact", "blocking")} for a in checklist]


def s3_gap_analyst(s: State, em: Emitter) -> str:
    _reconcile_client_answers(s)
    _refresh_clarifications(s)
    covered = bool(s["grill"].get("failure_quote")) or any(g["area"] == "core_edge_cases" for g in s["gaps"])
    out = ask(
        s, "gap_analyst", schemas.GapOut if covered else schemas.InitialGapOut,
        {"requirements": slim(s["requirements"]), "checklist": _coverage(s), "text": source_text(s),
         "language": s["meta"]["language"], "answers": s["grill"]["log"],
         "decision_hints": acceptance.decision_hints(s["requirements"]),
         "existing": [{k: g.get(k) for k in ("title", "area", "ask", "requirement_ids", "resolved_by")}
                      for g in s["gaps"]]},
    )  # fmt: skip
    if quote := getattr(out, "failure_quote", None):
        s["grill"]["failure_quote"] = quote

    def subject(g: State) -> tuple[str, frozenset[str], str]:
        return g["area"], frozenset(g.get("requirement_ids", [])), rules.normalize(g.get("ask") or g["title"])

    seen = {subject(g) for g in s["gaps"]}
    for g in s["gaps"]:
        if g.get("resolved_by"):
            seen.add(subject({**g, "requirement_ids": [g["resolved_by"]]}))
    added = 0
    for draft in out.gaps:
        if s["meta"]["llm_mode"] == "live" and draft.area in PROJECT_CONTEXT_AREAS and draft.kind == "missing":
            continue
        if subject(draft.model_dump()) not in seen:
            if draft.area in {"core_lifecycle", "core_access"}:
                draft.blocking = True
            # Legacy demo checkpoints may carry nonblocking tensions without source links.
            enforce_links = (
                draft.blocking or draft.requirement_ids or get_settings().judge_mode or s["meta"]["llm_mode"] == "live"
            )
            if (draft.kind == "conflicting" and enforce_links) or draft.area == "feasibility":
                linked = [r for r in s["requirements"] if r["id"] in draft.requirement_ids]
                if len(linked) != len(set(draft.requirement_ids)) or len(linked) < (
                    2 if draft.kind == "conflicting" else 1
                ):
                    raise rules.RuleViolation("A conflict needs linked source requirements.")
                for r in linked:
                    if not rules.is_grounded(s, r):
                        raise rules.RuleViolation("Missing source evidence for conflict.")
                    r["status"] = "conflicting"
                draft.blocking = True
            seen.add(subject(draft.model_dump()))
            s["gaps"].append(schemas.Gap(id=next_id(s["gaps"], "G"), **draft.model_dump()).model_dump())
            added += 1
    _refresh_clarifications(s)
    for unresolved in acceptance.unresolved_decisions(s["requirements"], s["gaps"]):
        s["gaps"].append(schemas.Gap(id=next_id(s["gaps"], "G"), **unresolved).model_dump())
        added += 1
    s["conflicts"] = [g["id"] for g in s["gaps"] if g["kind"] == "conflicting"]
    return f"Found {plural(added, 'new gap')}. {plural(len(rules.blocking_gaps(s)), 'gap')} would block the build."


PROJECT_CONTEXT_AREAS = frozenset({"budget", "deadline", "approver", "success"})


def next_grill_question(s: State) -> dict[str, Any] | None:
    """Pick one question, after leaving out gaps that are settled or were already discussed."""
    if s["grill"]["stopped"]:
        return None
    discussed = {e["gap_id"] for e in s["grill"]["log"]}
    gaps = [g for g in open_gaps(s) if g["id"] not in discussed]
    if not gaps:
        return None
    # Ask about the core product loop and scope before budget, date, approver, or success metrics.
    product_gaps = [g for g in gaps if g["area"] not in PROJECT_CONTEXT_AREAS]
    candidate_gaps = sorted(product_gaps or gaps, key=lambda g: (not g.get("blocking"), -g.get("impact", 0)))
    if efficient(s):
        # Ask about identity and scope before details. Leave deferred gaps open for the client.
        def priority(g: State) -> tuple[int, int]:
            urgent = g["kind"] == "conflicting" or g["area"] == "feasibility"
            return (0 if urgent else 1 if g["area"] in ("users", "scope") else 2 if g["blocking"] else 3, -g["impact"])

        ranked = sorted(candidate_gaps, key=priority)
        if not s["grill"]["log"] and (len(ranked) == 1 or priority(ranked[0]) < priority(ranked[1])):
            pick = ranked[0]["id"]
            report("griller.direct", avoided_calls=1)
        else:
            try:
                choice = ask(
                    s,
                    "gap_choice",
                    schemas.GapChoice,
                    {
                        "gaps": [
                            {k: g[k] for k in ("id", "area", "ask", "blocking", "impact", "kind")} for g in ranked
                        ],
                        "history": [{k: e[k] for k in ("question", "action", "answer")} for e in s["grill"]["log"]],
                        "source": source_text(s),
                    },
                )
                pick = choice.gap_id
            except InvalidModelOutput:
                # Only the ordering failed. Reuse a validated, open, undiscussed question.
                pick = ranked[0]["id"]
                report("griller.ranked_fallback", gap_id=pick)
        if pick is None:
            return None
        chosen = next((g for g in ranked if g["id"] == pick), None)
        if chosen is None:
            raise rules.RuleViolation("Question selection referenced an unknown gap.")
        direct_question = schemas.GrillQuestion(
            gap_id=pick, text=chosen["ask"], recommended=chosen["recommend"], why=chosen["why"], evidence=chosen["why"]
        )
        return {"qid": f"Q{len(s['grill']['log']) + 1}", **direct_question.model_dump()}
    if s["meta"]["llm_mode"] == "live":
        core = [g for g in candidate_gaps if g["area"].startswith("core_")]
        candidate_gaps = core or candidate_gaps
    log = [{k: e[k] for k in ("qid", "area", "question", "action", "answer")} for e in s["grill"]["log"]]
    syn = s["research"]["synthesis"]
    research = {k: syn[k] for k in ("summary", "table_stakes") if k in syn} if syn else None
    inputs = {
        "gaps": candidate_gaps,
        "requirements": slim(s["requirements"]),
        "log": log,
        "text": source_text(s),
        "research": research,
    }
    if s["meta"]["llm_mode"] == "mock":
        inputs["checklist"] = _coverage(s)
    if (
        get_settings().direct_single_gap
        and s["meta"]["llm_mode"] == "live"
        and len(gaps) == 1
        and gaps[0]["area"] == "core_edge_cases"
        and not gaps[0].get("depends_on")
        and not s["grill"]["log"]
    ):
        gap = gaps[0]
        direct = schemas.GrillQuestion(
            gap_id=gap["id"], text=gap["ask"], recommended=gap["recommend"], why=gap["why"], evidence=gap["why"]
        )
        report("griller.direct", avoided_calls=1)
        return {"qid": "Q1", **direct.model_dump()}
    out = ask(s, "griller", schemas.GrillOut, inputs)
    question = out.question
    selected = next((g for g in candidate_gaps if question and g["id"] == question.gap_id), None)
    if not selected:
        selected = next((g for g in candidate_gaps if g["area"] == "core_edge_cases"), None)
        if not selected:
            return None
        question = schemas.GrillQuestion(
            gap_id=selected["id"],
            text=selected["ask"],
            recommended=selected["recommend"],
            why=selected["why"],
            evidence=selected["why"],
        )
    assert question is not None
    if not (s["meta"]["llm_mode"] == "mock" and s["meta"]["sample"]):
        question.text, question.recommended = selected["ask"], selected["recommend"]
    return {"qid": f"Q{len(s['grill']['log']) + 1}", **question.model_dump()}


def apply_grill_answer(s: State, payload: dict[str, Any]) -> str:
    q = s["grill"]["current"]
    gap = next(g for g in s["gaps"] if g["id"] == q["gap_id"])
    action = payload["action"]
    said = {"answer": payload.get("answer"), "dont_know": q["recommended"]}.get(action) or ""
    if said.strip().lower().startswith("ask the client"):
        action = "ask_client"  # the suggestion was to ask, so there is no decision to record
    if action == "stop":
        s["grill"]["stopped"] = True
    else:
        gap["ask_client"] = action in ("ask_client", "dont_know") or gap["ask_client"]
        s["grill"]["log"].append(
            {
                "qid": q["qid"], "gap_id": gap["id"], "area": gap["area"], "title": gap["title"],
                "question": q["text"], "recommended": q["recommended"], "action": action,
                "answer": payload.get("answer") if action == "answer" else None,
                "has_authority": bool(payload.get("has_authority")), "at": now(), "integrated": False,
            }
        )  # fmt: skip
    s["grill"]["current"] = None
    return str(action)


def s4_grill_summary(s: State) -> str:
    log = s["grill"]["log"]
    answered = sum(e["action"] == "answer" for e in log)
    return f"Asked {plural(len(log), 'question')}. You answered {answered}."


def s5_integrator(s: State, em: Emitter) -> str:
    todo = [e for e in s["grill"]["log"] if not e["integrated"]]
    answers = [e for e in todo if e["action"] == "answer" and e["has_authority"]]
    sentences: dict[str, schemas.IntegratedItem] = {}
    if answers and not efficient(s):
        out = ask(
            s, "integrator", schemas.IntegrateOut,
            {"answers": [{k: e[k] for k in ("qid", "title", "question", "answer", "gap_id")} for e in answers]},
        )  # fmt: skip
        sentences = {i.qid: i for i in out.items}
    gaps = {g["id"]: g for g in s["gaps"]}
    for e in todo:
        e["integrated"] = True
        gap = gaps[e["gap_id"]]
        rid = next_id(s["requirements"], "R")
        kind = "constraint" if e["area"] in ("budget", "deadline") else "feature"
        if e["action"] == "answer":
            item = sentences.get(e["qid"])
            answer = str(e["answer"])
            if efficient(s) and not gap.get("requirement_ids"):
                answer = f"{e['question']} — {answer}"
            add_requirement(
                s,
                requirement(
                    rid, item.requirement if item and not gap.get("requirement_ids") else answer,
                    "internally_confirmed" if e["has_authority"] else "proposed", category=kind,
                    area=e["area"], from_gap=gap["id"], grill_ref=e["qid"], has_authority=e["has_authority"],
                ),
            )  # fmt: skip
            if not e["has_authority"]:
                gap.update(ask_client=True, resolved_by=None)
            else:
                gap["resolved_by"] = rid
        elif e["action"] == "dont_know":  # keep the suggestion as an assumption; the gap stays open
            add_requirement(
                s,
                requirement(rid, e["recommended"], "assumed", category=kind, area=e["area"], from_gap=gap["id"]),
            )
    done = sum(e["action"] == "answer" for e in todo)
    return f"Added {plural(done, 'item')} from your answers. {plural(len(open_gaps(s)), 'gap')} still open."


# ---------- Lobby ----------


def s6_router(s: State, em: Emitter) -> str:
    cfg = get_settings()
    research = s["research"]
    if research["stale"]:
        research.update(candidates=[], competitors=[], queries=[], removed=0, synthesis=None, stale=False)
        research.pop("discovery", None)
        innovation = s["innovation"]
        innovation["next_idea_id"] = max(innovation.get("next_idea_id", 1), int(next_id(innovation["ideas"], "I")[1:]))
        innovation["ideas"] = [i for i in innovation["ideas"] if i["status"] != "suggested"]
        innovation.update(hero_idea=None, originality_report=None, feedback=[])
        innovation.pop("bucket_notes", None)
        s["qa"]["retries"]["originality"] = 0
    route, reason = rules.route_research(s, cfg.research_enabled, get_thresholds()["router"]["category_confidence_min"])
    if route == "research" and s["meta"]["llm_mode"] == "live" and not cfg.tavily_api_key:
        route, reason = "skip", "No search key is set, so research cannot run."
    research.update(route=route, reason=reason, outcome="pending" if route == "research" else "skipped")
    return reason


# ---------- Research Lab ----------


def _job(s: State) -> str:
    features = [r["text"] for r in _client_requirements(s) if r.get("category", "feature") == "feature"]
    original = s["source"]["documents"][0]["text"]
    return " ".join(dict.fromkeys([original, *features]))


_GENERIC_TERMS = {
    "a",
    "an",
    "the",
    "my",
    "our",
    "i",
    "we",
    "to",
    "and",
    "for",
    "of",
    "with",
    "can",
    "want",
    "need",
    "make",
    "create",
    "build",
    "get",
    "where",
    "will",
    "app",
    "apps",
    "mobile",
    "web",
    "application",
    "website",
    "software",
    "platform",
    "tool",
    "project",
    "system",
    "features",
    "best",
    "examples",
    "user",
    "users",
    "product",
    "products",
    "online",
}


def _task_words(text: str) -> list[str]:
    return [w for w in re.findall(r"[^\W_]+", text.casefold()) if w not in _GENERIC_TERMS and len(w) > 1]


def s7_sanitizer(s: State, em: Emitter) -> str:
    out = ask(
        s, "query_planner", schemas.QueryOut,
        {"job": _job(s), "requirements": _client_requirements(s)},
    )  # fmt: skip
    private = [s["meta"]["client_name"], s["meta"]["title"]]
    clean = [rules.sanitize_query(clean_untrusted(q), private) for q in out.queries]
    s["research"]["removed"] = sum(a != b for a, b in zip(out.queries, clean, strict=True))
    words = _task_words(rules.sanitize_query(clean_untrusted(_job(s)), private))
    anchors = set(words)
    required = 1 if len(anchors) == 1 else 2
    queries = [q for q in clean if len(anchors.intersection(_task_words(q))) >= required]
    # Prefer the query covering the widest range of the stated job over a single constraint.
    actions = [
        set(_task_words(r["text"])) for r in _client_requirements(s) if r.get("category", "feature") == "feature"
    ]

    def job_match(q: str) -> tuple[int, int]:
        terms = anchors.intersection(_task_words(q))
        return sum(len(terms & action) >= min(2, len(action)) for action in actions if action), len(terms)

    queries.sort(key=job_match, reverse=True)
    if words and (not queries or (len(actions) > 1 and job_match(queries[0])[0] < 2)):
        combined = " ".join(dict.fromkeys(words))[:160].strip()
        queries.insert(0, combined)
    s["research"]["queries"] = list(dict.fromkeys(queries))[:5]
    return f"Prepared {len(s['research']['queries'])} safe search queries."


def s8_scout(s: State, em: Emitter) -> str:
    research = s["research"]
    queries = research["queries"]
    research["candidates"] = []
    discovery: dict[str, Any] = {"status": "no_queries", "result_count": 0, "candidate_count": 0, "errors": []}
    research["discovery"] = discovery
    if not queries:
        return "No usable search queries were available."
    provider = search_provider(s["meta"]["llm_mode"])
    results = list({r["url"]: r for r in provider.search(queries)}.values())
    failures = provider.failures if isinstance(provider, TavilySearch) else []
    discovery.update(result_count=len(results), errors=failures)
    if not results:
        discovery["status"] = "partial" if failures else "empty"
        return (
            "Search returned no results from the queries that completed." if failures else "Search returned no results."
        )
    limits = get_thresholds()["competitors"]
    maximum = min(3, limits["max"]) if efficient(s) else limits["max"]
    out = ask(
        s, "scout", schemas.ScoutOut,
        {"results": results, "max": maximum, "category": s["meta"]["category"],
         "job": _job(s), "requirements": _client_requirements(s)},
    )  # fmt: skip
    known = {r["url"]: r for r in results}
    kept = []
    for c in out.competitors:
        reason = c.fit_reason.strip()
        source = known.get(c.url)
        if source and source["name"].strip() and c.job_fit_score >= 3 and reason:
            data = c.model_dump()
            data.update(fit_reason=reason, discovery_title=source["name"], discovery_snippet=source["snippet"])
            if s["meta"]["llm_mode"] == "live":
                data["name"] = source["name"]
            kept.append(data)
            del known[c.url]
    if efficient(s):
        kept.sort(key=lambda r: -r["job_fit_score"])
    research["candidates"] = kept[:maximum]
    count = len(research["candidates"])
    discovery.update(status="partial" if failures else "matched" if count else "filtered", candidate_count=count)
    note = " Some queries failed." if failures else ""
    if not count:
        return f"Search returned {len(results)} results. None met the fit criteria.{note}"
    return f"Found {plural(count, 'candidate')} for you to review.{note}"


def _review_snippets(mode: str, name: str) -> list[str]:
    if mode != "live" or not get_settings().tavily_api_key:
        return []
    try:
        results = search_provider(mode).search([f"{name} complaints reviews"])
    except RuntimeError as exc:
        report("reviews.unavailable", category=classify(exc)[0])
        return []
    return [clean_untrusted(str(r.get("snippet", ""))) for r in results if r.get("snippet")]


def explore_one(s: State, competitor: dict[str, Any]) -> dict[str, Any]:
    """One explorer. Runs in parallel with the others and shares nothing with them."""
    mode = s["meta"]["llm_mode"]
    host = urlparse(competitor["url"]).hostname or ""
    page = browser_provider(mode, get_settings().artifacts).capture(competitor["url"], {host})
    base = {
        **competitor, "access": page["access"], "reachable": page["reachable"],
        "evidence_url": page.get("final_url") or competitor["url"],
        "palette": page["palette"], "palette_source": page.get("palette_source"), "screenshot": page.get("screenshot"),
        "capture_status": page.get("capture_status"), "capture_error": page.get("capture_error"),
        "final_url": page.get("final_url"), "page_title": page.get("page_title"),
        "features": [], "flow": [], "flow_basis": "inferred", "complaints": [],
    }  # fmt: skip
    if page["access"] == "blocked":
        return {**base, "error": page.get("error") or page.get("capture_error") or "No reviewable page was available"}
    if not page["text"].strip() and not page.get("_image"):
        return {**base, "access": "blocked", "error": "No readable content"}
    reviews = _review_snippets(mode, competitor["name"])
    inputs = {
        "name": competitor["name"],
        "url": competitor["url"],
        "text": page["text"],
        "reviews": reviews,
        "language": s["meta"]["language"],
        "_image": page.get("_image"),
    }
    base["review_basis"] = "page_and_image" if inputs["_image"] else "page_text"
    try:
        out = ask(s, "explorer", schemas.ExplorerOut, inputs)
    except RecoverableError as exc:
        if not inputs["_image"] or not page["text"].strip():
            raise
        # The independently captured page is still evidence, even if vision is unavailable.
        status = 503 if isinstance(exc, ServiceUnavailable) else None
        report("explorer.text_fallback", status=status, reason=type(exc).__name__)
        base.update(review_basis="page_text", vision_error="HTTP 503" if status else str(exc))
        inputs.pop("_image")
        try:
            out = ask(s, "explorer", schemas.ExplorerOut, inputs)
        except RecoverableError as text_error:
            return {**base, "access": "blocked", "review_basis": None, "error": str(text_error)}
    result = {**base, **out.model_dump()}
    if mode == "live":
        # Match to this capture only. Keep unverified model labels out of downstream inputs.
        lines = [line.strip() for line in page["text"].splitlines() if line.strip()]
        evidence = {}
        for feature in out.features:
            key = rules.normalize(feature)
            line = next((line for line in lines if key and key in rules.normalize(line)), None)
            if line:
                evidence[feature] = {"url": base["evidence_url"], "quote": line, "basis": "source_reported"}
        result.update(
            features=list(evidence),
            feature_evidence=evidence,
            unverified_features=[f for f in out.features if f not in evidence],
        )
        normalized_sources = [rules.normalize(x) for x in [page["text"], *reviews]]
        result["complaints"] = [
            c
            for c in out.complaints
            if rules.normalize(c) and any(rules.normalize(c) in text for text in normalized_sources)
        ]
        if any(rules.normalize(step) not in rules.normalize(page["text"]) for step in out.flow):
            result["flow_basis"] = "inferred"
    return result


def s10_synthesizer(s: State, em: Emitter) -> str:
    reviewed = [c for c in s["research"]["competitors"] if c.get("access") != "blocked"]
    comps = [{k: c[k] for k in ("name", "features", "flow", "flow_basis", "complaints")} for c in reviewed]
    if not comps:
        s["research"].update(synthesis=None, outcome="unreadable", reason="No selected product could be reviewed.")
        return str(s["research"]["reason"])
    for comp, source in zip(comps, reviewed, strict=True):
        if "feature_evidence" in source:
            # Several labels can match the same full source line. Send it once per product.
            labels_by_quote: dict[str, list[str]] = {}
            for label, record in source["feature_evidence"].items():
                if label in comp["features"]:
                    labels_by_quote.setdefault(record["quote"], []).append(label)
            comp["quotes"] = [{"quote": quote, "labels": labels} for quote, labels in labels_by_quote.items()]
    out = ask(s, "synthesizer", schemas.SynthesisOut, {"competitors": comps, "language": s["meta"]["language"]})
    supported = {c["name"]: set(c["features"]) for c in comps}
    matrix = [
        {"feature": row.feature, "products": [p for p in row.products if row.feature in supported.get(p, set())]}
        for row in out.matrix
    ]
    matrix = [row for row in matrix if row["products"]]
    if not matrix:
        matrix = [
            {"feature": f, "products": [c["name"] for c in comps if f in c["features"]]}
            for f in out.features
            if any(f in c["features"] for c in comps)
        ]
    basis = "observed" if all(c["flow_basis"] == "observed" for c in comps) else "inferred"
    s["research"]["outcome"] = "reviewed"
    s["research"]["reason"] = f"Reviewed {len(comps)} selected sources. Flow basis: {basis}."
    features = list(dict.fromkeys(f for c in comps for f in c["features"] if f.strip()))
    summary = rules.research_summary(comps)
    groups = rules.feature_groups(reviewed)
    pending: dict[str, list[dict[str, Any]]] = {}
    for row in out.matrix:
        if row.labels:
            labels = {name: label for name, label in row.labels.items() if name in row.products}
            if rules.shared_sources(reviewed, {row.feature: labels}):
                groups.setdefault(row.feature, {}).update(labels)
            elif s["meta"]["llm_mode"] == "live" and len(pending) < 12:
                records = rules.citations(reviewed, row.feature, labels)
                if records and all(r["quote"] for r in records):
                    pending[row.feature] = records
    evidence = rules.shared_sources(reviewed, groups)
    if pending:
        review = ask(s, "verifier", schemas.CapabilityReview, {"review_stage": "capability", "candidates": pending})
        if isinstance(review, schemas.CapabilityReview):
            mappings = {f: {r["product"]: r["label"] for r in rows} for f, rows in pending.items()}
            verified = rules.shared_sources(reviewed, mappings, [p.model_dump() for p in review.proofs])
            evidence.update(verified)
    common = list(evidence)
    matrix = [row for row in matrix if row["feature"] not in evidence]
    for feature, records in evidence.items():
        matrix.append({"feature": feature, "products": [r["product"] for r in records]})
    s["research"]["synthesis"] = {
        **out.model_dump(),
        "matrix": matrix,
        "flow_basis": basis,
        "flow": [step for step in out.flow if any(step in c["flow"] for c in comps)],
        "summary": summary,
        "features": features,
        "table_stakes": common,
        "shared_evidence": evidence,
    }
    return f"Compared {plural(len(features), 'feature')}. {len(common)} shared."


# ---------- Idea Studio ----------


def _client_requirements(s: State) -> list[dict[str, Any]]:
    return [r for r in slim(s["requirements"]) if r["status"] == "client_confirmed"]


def s11_abstractor(s: State, em: Emitter) -> str:
    client_reqs = _client_requirements(s)
    valid_ids = {r["id"] for r in client_reqs}
    synthesis = s["research"]["synthesis"]
    if efficient(s) and synthesis:
        # Matrix rows duplicate features and are retained in state for inspection.
        synthesis = {k: v for k, v in synthesis.items() if k != "matrix"}
    out = ask(
        s, "abstractor", schemas.AbstractOut,
        {"synthesis": synthesis, "requirements": client_reqs,
         "complaints": [x for c in s["research"]["competitors"] for x in c["complaints"]],
         "language": s["meta"]["language"]},
    )  # fmt: skip
    needs = [n.model_dump() for n in out.needs if n.requirement_id in valid_ids]
    s["innovation"].update(needs=needs, pain_points=out.pain_points)
    return f"Found {plural(len(needs), 'need')} behind the features."


def s12_ideator(s: State, em: Emitter) -> str:
    inn = s["innovation"]
    client_reqs = _client_requirements(s)
    valid_ids = {r["id"] for r in client_reqs}
    reviewed = [c for c in s["research"]["competitors"] if c.get("access") != "blocked"]
    synthesis = s["research"].get("synthesis") or {}
    observations = {f for c in reviewed for f in c["features"]}
    validated = rules.validated_sources(reviewed, synthesis)
    observations.update(validated)
    shared = set(synthesis.get("table_stakes", [])) & validated.keys()
    # A pre-capture inventory can inform provisional drafts on literal labels
    # only. Package review still requires independent, reachable citations.
    inventory_only = all(not any(k in c for k in ("url", "evidence_url", "feature_evidence")) for c in reviewed)
    if inventory_only:
        shared = {
            f for f in synthesis.get("table_stakes", []) if len({c["name"] for c in reviewed if f in c["features"]}) > 1
        }
    needs = {n["id"]: n["requirement_id"] for n in inn["needs"]}
    complaints = {c for product in reviewed for c in product.get("complaints", [])}
    out = ask(
        s, "ideator", schemas.IdeateOut,
        {"needs": inn["needs"], "pain_points": inn["pain_points"], "requirements": client_reqs,
         "observed_features": sorted(observations), "table_stakes": sorted(shared),
         "reported_complaints": sorted(complaints),
         "competitor_palettes": [c["palette"] for c in reviewed],
         "feedback": inn["feedback"], "language": s["meta"]["language"]},
    )  # fmt: skip

    def grounded(idea: schemas.IdeaDraft) -> bool:
        if s["meta"]["llm_mode"] == "mock":
            return True
        if not rules.idea_supported(idea.model_dump(), observations, shared, inventory_only=inventory_only):
            return False
        if idea.basis == "need":
            return needs.get(idea.link) == idea.requirement_id
        if idea.basis == "pain":
            return idea.link in complaints
        if idea.basis == "analogy":
            return idea.link in observations
        return idea.bucket == "differentiate"

    drafts = [i.model_dump() for i in out.ideas if i.requirement_id in valid_ids and i.job_help.strip() and grounded(i)]
    inject = s["meta"]["options"].get("inject", [])
    if "clone_idea_always" in inject or ("clone_idea" in inject and not inn["feedback"]):
        from .mock import _fixture

        fallback_rid = next(iter(sorted(valid_ids)), "")
        drafts.append(
            {
                **_fixture()["ideator_clone"],
                "copied_from_competitor": True,
                "requirement_id": fallback_rid,
                "job_help": "Helps users track arrival.",
            }
        )
    next_number = max(inn.get("next_idea_id", 1), int(next_id(inn["ideas"], "I")[1:]))
    kept = [i for i in inn["ideas"] if i["status"] != "suggested"]
    known_titles = {rules.normalize(i.get("title", "")) for i in kept}
    added = []
    for draft in drafts:
        title = rules.normalize(draft["title"])
        if title in known_titles:
            continue
        known_titles.add(title)
        idea = schemas.Idea(id=f"I{next_number}", hero=draft["title"] == out.hero_title, **draft).model_dump()
        next_number += 1
        added.append(idea)
    hero = next((i["id"] for i in added if i["hero"]), None)
    notes = {
        "adopt": (
            f"{plural(len(shared), 'feature')} appeared on multiple reviewed sources. "
            "No adoption proposal met the scope and originality criteria."
            if shared
            else "The reviewed sources did not establish a shared feature to adopt."
        ),
        "improve": (
            f"{plural(len(observations), 'observed feature')} informed the review. "
            "No improvement proposal met the evidence and scope criteria."
            if observations
            else "The reviewed sources did not establish a feature to improve."
        ),
        "differentiate": "No distinct proposal met the project's needs and constraints.",
        "avoid": (
            f"{plural(len(complaints), 'sourced complaint')} informed the review. "
            "No omission was supported for this project."
            if complaints
            else "No specific omission was supported by the confirmed needs and reviewed sources."
        ),
    }
    inn.update(
        ideas=kept + added,
        next_idea_id=next_number,
        hero_idea=hero,
        bucket_notes=notes,
        design_directions=[d.model_dump() for d in out.design_directions],
    )
    return f"Proposed {plural(len(added), 'idea')} and {len(out.design_directions)} design directions."


def s13_critic(s: State, em: Emitter) -> str:
    ideas = s["innovation"]["ideas"]
    client_reqs = [r for r in slim(s["requirements"]) if r["status"] in schemas.CONFIRMED]
    fields = ("id", "title", "description", "bucket", "requirement_id", "job_help")
    out = ask(
        s, "critic", schemas.CriticOut,
        {"ideas": [{k: i[k] for k in fields} for i in ideas],
         "requirements": client_reqs, "language": s["meta"]["language"]},
    )  # fmt: skip
    scores = {x.idea_id: x for x in out.scores}
    confirmed = {rules.normalize(r["text"]).rstrip(".!?") for r in client_reqs}
    for i in ideas:
        if i["status"] != "suggested":
            continue
        x = scores.get(i["id"])
        if not x or x.restates_requirement or rules.normalize(i["description"]).rstrip(".!?") in confirmed:
            reason = "Restates a requirement." if x else "Missing critic assessment."
            i.update(status="rejected", release="Cut", reason=reason, hero=False)
            continue
        release = "Cut" if (not x.helps_job or x.fit < 3) else x.release
        i.update(value=x.value, effort=x.effort, fit=x.fit, release=release, reason=x.reason)
        if release == "Cut" and not i.get("copied_from_competitor"):
            i["status"] = "rejected"
    # Keep the client shortlist focused. A convention can still appear as an evaluated
    # reference when it cannot join the shortlist within the originality limit.
    suggested = rules.pending_ideas(s)
    suggested.sort(key=lambda i: (i["release"] == "MVP", i["fit"], i["value"], -i["effort"]), reverse=True)
    shortlist_size = 2
    adopt_limit = get_thresholds()["originality"]["adopt_share_max"]
    adopt_slots = int(min(len(suggested), shortlist_size) * adopt_limit)
    shortlisted: list[dict[str, Any]] = []
    for idea in suggested:
        if idea.get("copied_from_competitor"):
            # Exclude from the shortlist and retain the draft for the Originality Guard.
            idea.update(release="Cut", hero=False)
        elif idea["bucket"] == "adopt" and adopt_slots == 0:
            idea.update(release="Cut", status="rejected", hero=False)
            idea["reason"] += " Research reference only. Adoption would exceed the shortlist's originality limit."
        elif len(shortlisted) < shortlist_size:
            shortlisted.append(idea)
            adopt_slots -= int(idea["bucket"] == "adopt")
        else:
            idea.update(release="Cut", status="rejected", hero=False)
            idea["reason"] += " Cut to keep the client shortlist focused."
    s["innovation"]["hero_idea"] = next((i["id"] for i in shortlisted if i["hero"]), None)
    if not shortlisted:
        return str(rules.idea_summary(s)["message"])
    mvp = sum(i["release"] == "MVP" for i in shortlisted)
    return f"{mvp} of {len(ideas)} ideas fit the first release."


def s14_originality(s: State, em: Emitter) -> str:
    inn, comps = s["innovation"], s["research"]["competitors"]
    active = [i for i in inn["ideas"] if i["status"] == "suggested"]
    out = ask(
        s, "originality", schemas.LookAlikeOut,
        {"ideas": [{k: i[k] for k in ("id", "title", "description")} for i in active],
         "features": [f for c in comps for f in c["features"]]},
    )  # fmt: skip
    report = originality.evaluate(inn, comps, get_thresholds()["originality"], out.look_alike_ids)
    inn["originality_report"] = report
    if report["passed"]:
        inn["feedback"] = []
        if not rules.pending_ideas(s):
            return str(rules.idea_summary(s)["message"])
        return "Every idea passed the originality checks."
    inn["feedback"] = report["problems"]
    return f"Rejected: {report['problems'][0]['reason']}"


# ---------- Writing Room ----------

CLOSING = [
    (
        "Who approves the final scope",
        "Who on your side gives the final yes?",
        "We need one name for approvals.",
    ),
    (
        "Anything missing",
        "Is anything important missing from this brief?",
        "It is cheaper to add it now than later.",
    ),
    (
        "First success",
        "What would make you call the first release a success?",
        "It tells us what to protect.",
    ),
]


def _refresh_clarifications(s: State) -> None:
    """Repair old generated wording without removing a blocker or changing its identity."""
    requirements = {r["id"]: r for r in s["requirements"]}
    for gap in open_gaps(s):
        ids = gap.get("requirement_ids", [])
        if len(ids) != 1 or ids[0] not in requirements:
            continue
        ask = gap.get("ask", "")
        lifecycle = (
            gap["area"] == "core_lifecycle"
            and ask.startswith("Which changes may ")
            and ask.endswith(" after creation, and what happens to related records?")
        )
        access = (
            gap["area"] == "core_access"
            and ask.startswith("How does ")
            and ask.endswith(" when proof is missing or belongs to another actor?")
        )
        if not (lifecycle or access):
            continue
        rid = ids[0]
        drafts = acceptance.unresolved_decisions([requirements[rid]], [])
        replacement = next((d for d in drafts if d["area"] == gap["area"]), None)
        if replacement:
            for field in ("ask", "title", "why", "recommend"):
                gap[field] = replacement[field]
        else:
            gap.update(
                title=f"{'Lifecycle' if lifecycle else 'Access'} policy for {rid}",
                why=f"The role and its authority need clarification for {rid}.",
                ask=(
                    f"For {rid}, who can make changes after creation, and how should related records be handled?"
                    if lifecycle
                    else f"For {rid}, who can act, how is control verified, and what if verification fails?"
                ),
                recommend="Ask the client to specify the policy before implementation.",
            )


def _reconcile_client_answers(s: State) -> None:
    """Repair interrupted links only for an evidenced settlement, never from mere submission."""
    if s.get("baseline") or not s["client_rounds"]:
        return
    rules.restore_client_decisions(s)
    gaps = {g["id"]: g for g in s["gaps"]}
    reqs = {r["id"]: r for r in s["requirements"]}
    records = rules.client_answer_records(s)
    for packet in s["client_rounds"]:
        for question in packet["questions"]:
            d = question.get("decision") or {}
            gid = question.get("gap_id")
            source = f"client-{question['id']}"
            record = records.get(source)
            if not (
                gid in gaps
                and d.get("gap_ids") == [gid]
                and record
                and record["respondent"].strip()
                and record["round"] == packet["round"]
                and rules.quote_in_source(s, record["answer"], source)
            ):
                continue
            answer = record["answer"].strip()
            target = reqs.get(d.get("requirement_id"))
            # A saved decision may still point at the provisional PM record instead
            # of the distinct requirement created from this exact client response.
            confirmed = [
                r
                for r in s["requirements"]
                if r["status"] == "client_confirmed"
                and r.get("from_gap") == gid
                and rules.is_grounded(s, r)
                and any(e["source_id"] == source and e["quote"].strip() == answer for e in r["evidence"])
            ]
            if len(confirmed) > 1 or d.get("partial_answer"):
                continue
            if confirmed:
                target = confirmed[0]
            if not target or target.get("from_gap") != gid:
                continue
            gap = gaps[gid]
            if gap.get("resolved_by") not in (None, target["id"]):
                continue
            if confirmed:
                d["requirement_id"] = question["requirement_id"] = target["id"]
                record["question"]["requirement_id"] = target["id"]
            if (
                d.get("settled_by") == source
                and target["status"] in {"proposed", "assumed"}
                and not target.get("has_authority")
            ):
                target.update(
                    text=answer,
                    status="client_confirmed",
                    has_authority=False,
                    note=None,
                    evidence=[{"source_id": source, "quote": answer}],
                )
            if not (
                target["status"] == "client_confirmed"
                and rules.is_grounded(s, target)
                and rules.linked_client_answer(target, records) == record
            ):
                continue
            d.update(settled_by=source, recommended=target["text"])
            gap.update(resolved_by=target["id"], ask_client=False)
            # Keep superseded PM input in the audit trail, outside the active requirements.
            for other in list(s["requirements"]):
                if (
                    other.get("from_gap") == gid
                    and other.get("grill_ref")
                    and not other.get("has_authority")
                    and other["status"] in {"proposed", "assumed"}
                    and not any(other["id"] in g.get("requirement_ids", []) for g in s["gaps"])
                    and not any(a.get("requirement_id") == other["id"] for a in rules.archived_decisions(s))
                ):
                    d.setdefault("superseded_proposals", []).append(other)
                    s["requirements"].remove(other)


def s15_merger(s: State, em: Emitter) -> str:
    _reconcile_client_answers(s)
    _refresh_clarifications(s)
    unproven = rules.ungrounded(s) + rules.unlinked_internal(s) + rules.misplaced_reference(s)
    approved = {r["id"] for r in s["requirements"] if r["status"] == "approved_scope"}
    unproven = [rid for rid in unproven if rid not in approved]
    # The Checker reports these first. This station repairs them when the brief is sent back.
    for rid in unproven if s["qa"]["feedback"].get("15") else []:
        r = next(r for r in s["requirements"] if r["id"] == rid)
        r.update(status="assumed", evidence=[], note="Moved to assumptions because its proof could not be found.")
    for gap in s["gaps"]:
        if gap.get("resolved_by") in unproven:
            gap.update(resolved_by=None, ask_client=True)
    gaps = open_gaps(s)
    decisions: list[dict[str, Any]] = []
    if gaps:
        out = ask(
            s, "merger", schemas.MergeOut,
            {"gaps": gaps, "checklist": _coverage(s)},
        )  # fmt: skip
        known = {g["id"] for g in gaps}
        decisions = [d.model_dump() for d in out.decisions if d.gap_ids and set(d.gap_ids) <= known]
        # A response can settle only one independently tracked gap at a time.
        seen_gaps: set[str] = set()
        unique = []
        for decision in decisions:
            ids = decision["gap_ids"]
            if len(ids) == 1 and ids[0] not in seen_gaps:
                decision["requirement_id"] = None
                unique.append(decision)
                seen_gaps.add(ids[0])
        decisions = unique
        if s["meta"]["llm_mode"] == "live":
            # Preserve each unresolved decision and its analyst-authored proposal.
            by_gap = {g["id"]: g for g in gaps}
            for d in decisions:
                d["recommended"] = " ".join(by_gap[gid]["recommend"] for gid in d["gap_ids"])
        covered = {g for d in decisions for g in d["gap_ids"]}
        for g in gaps:  # a model may merge gaps but never lose one
            if g["id"] not in covered:
                decisions.append(
                    schemas.Decision(
                        id="", title=g["title"], recommended=g["recommend"], gap_ids=[g["id"]]
                    ).model_dump()
                )
    by_id = {g["id"]: g for g in gaps}

    def rank(d: dict[str, Any]) -> tuple[int, int, int]:
        linked = [by_id[g] for g in d["gap_ids"] if g in by_id]
        return (
            -max(int(g["blocking"]) for g in linked),
            -max(int(g["ask_client"]) for g in linked),
            -max(int(g["impact"]) for g in linked),
        )

    decisions.sort(key=rank)
    targets: dict[str, list[str]] = {}
    for r in s["requirements"]:
        needs_yes = r["status"] in ("assumed", "proposed") or (
            r["status"] == "internally_confirmed" and not r["has_authority"]
        )
        if needs_yes and r["from_gap"] in by_id:
            targets.setdefault(r["from_gap"], []).append(r["id"])
        if needs_yes and r["from_gap"] not in by_id:  # an open gap already asks about this
            decisions.append(
                schemas.Decision(
                    id="", title=f"Confirm: {r['text']}", options=["Yes, that is right", "No, change it"],
                    recommended="Yes, that is right", requirement_id=r["id"],
                ).model_dump()
            )  # fmt: skip
    for decision in decisions:
        if decision["gap_ids"]:
            candidates = targets.get(decision["gap_ids"][0], [])
            if len(candidates) == 1:
                decision["requirement_id"] = candidates[0]
    lo = get_thresholds()["questions"]["min"]  # offline demo closing questions
    asked = {q["text"] for rnd in s["client_rounds"] for q in rnd["questions"]}
    # Fixed closing questions belong only to the offline demonstration.
    demo = s["meta"]["llm_mode"] == "mock" and not s["grill"].get("failure_quote")
    for title, text, _ in CLOSING if demo else []:
        if len(decisions) < lo and text not in asked:
            decisions.append(schemas.Decision(id="", title=title).model_dump())

    def subject(d: dict[str, Any]) -> tuple[Any, ...]:
        return tuple(d["gap_ids"]), d["requirement_id"], d["title"] if not (d["gap_ids"] or d["requirement_id"]) else ""

    archived = rules.archived_decisions(s)
    used = {d["id"] for d in archived}
    previous = {subject(d): d["id"] for d in s["decisions"]}
    reserved = [*s["decisions"], *archived]
    for d in decisions:
        did = previous.get(subject(d))
        if not did or did in used:
            did = next_id(reserved, "D")
        d["id"] = did
        used.add(did)
        reserved.append(d)
    s["decisions"] = decisions
    return f"Merged {plural(len(gaps), 'gap')} into {plural(len(decisions), 'decision')}."


def _question_input(s: State, d: dict[str, Any]) -> dict[str, Any]:
    gaps = {g["id"]: g for g in s["gaps"]}
    closing = {title: (text, why) for title, text, why in CLOSING}
    if d["gap_ids"]:
        g = gaps[d["gap_ids"][0]]
        text = " ".join(gaps[gid]["ask"] for gid in d["gap_ids"])
        why = g["why"]
        for packet in reversed(s["client_rounds"]):
            prior = next((q for q in packet["questions"] if q.get("gap_id") == g["id"]), None)
            if prior and (prior.get("decision") or {}).get("partial_answer"):
                prior_answer = next((a["answer"] for a in packet["answers"] if a["question_id"] == prior["id"]), "")
                text = f"You said “{prior_answer}”. Please clarify only the remaining part of this question: {text}"
                break
    elif d["requirement_id"]:
        r = next(r for r in s["requirements"] if r["id"] == d["requirement_id"])
        text = f"We noted this: \u201c{r['text']}\u201d. Is that right?"
        why = "Our project manager suggested this." if r["grill_ref"] else "We assumed this. You did not say it."
    else:
        text, why = closing[d["title"]]
    return {"id": d["id"], "title": d["title"], "ask": text, "why": why, "options": d["options"]}


def s16_question_strategist(s: State, em: Emitter) -> str:
    items = [_question_input(s, d) for d in s["decisions"]]
    if not items:
        s["questions"] = []
        return "No unresolved client decisions."
    if efficient(s) and not s["qa"]["feedback"].get("16") and all(len(d["gap_ids"]) <= 1 for d in s["decisions"]):
        out = schemas.QuestionOut(
            questions=[
                schemas.Question(text=d["ask"], why=d["why"], decision_id=d["id"], options=d["options"]) for d in items
            ]
        )
    else:
        out = ask(
            s, "question_strategist", schemas.QuestionOut,
            {"decisions": items, "text": source_text(s), "language": s["meta"]["language"],
             "feedback": s["qa"]["feedback"].get("16", [])},
        )  # fmt: skip
    known = {d["id"]: d for d in s["decisions"]}
    chosen: list[dict[str, Any]] = []
    texts: set[str] = set()
    selected_ids: set[str] = set()
    for q in out.questions:
        key = rules.normalize(q.text)
        if key and q.decision_id and q.decision_id in known and q.decision_id not in selected_ids and key not in texts:
            selected_ids.add(q.decision_id)
            texts.add(key)
            draft = q.model_dump()
            if (
                s["meta"]["llm_mode"] == "live"
                and known[q.decision_id]["gap_ids"]
                and not (efficient(s) and s["qa"]["feedback"].get("16"))
            ):
                draft["text"] = _question_input(s, known[q.decision_id])["ask"]
            chosen.append(draft)
    have = {q["decision_id"] for q in chosen}
    for i in items:  # top up if the model returned too few
        if i["id"] not in have:
            chosen.append(
                schemas.Question(text=i["ask"], why=i["why"], options=i["options"], decision_id=i["id"]).model_dump()
            )
    for n, item in enumerate(chosen, 1):
        item["text"] = re.sub(r"^(?:Q?\d+[.):]\s+)+", "", " ".join(item["text"].split()))
        gap_ids = known[item["decision_id"]]["gap_ids"]
        item.update(id=f"C{len(s['client_rounds']) + 1}-{n}", gap_id=gap_ids[0] if gap_ids else None)
    s["questions"] = chosen
    return f"Chose {plural(len(chosen), 'question')} for the client."


def _align_definitions(s: State, sources: dict[str, str]) -> None:
    """Keep glossary terms and alias rules fixed. Only copy confirmed definitions verbatim."""
    confirmed = {r["id"]: r for r in s["requirements"] if r["status"] in schemas.CONFIRMED}
    for entry in s["glossary"]:
        term = rules.normalize(entry["term"])
        if not term:
            continue
        pattern = rf"(?<!\w){re.escape(term)}(?!\w)"
        matches = [r for r in confirmed.values() if re.search(pattern, rules.normalize(r["text"]))]
        explicit = [
            r
            for r in matches
            if r.get("area") == "core_processing"
            and re.search(
                pattern + r"\s*(?:=|equals\b|means\b|is defined as\b|is calculated\b)", rules.normalize(r["text"])
            )
        ]
        if len(explicit) == 1:
            entry["definition"] = explicit[0]["text"]
        elif not explicit:
            source = confirmed.get(sources.get(entry["term"], ""))
            if source and source in matches and source.get("area") == "core_processing":
                entry["definition"] = source["text"]


def s17_writer(s: State, em: Emitter) -> str:
    _align_definitions(s, {})
    facts = [r for r in s["requirements"] if r["status"] in schemas.CONFIRMED]
    out = ask(
        s, "writer", schemas.WriterOut,
        {"title": s["meta"]["title"], "requirements": slim(facts), "glossary": s["glossary"],
         "research_ran": bool(s["research"]["synthesis"]), "language": s["meta"]["language"],
         "feedback": s["qa"]["feedback"].get("17", [])},
    )  # fmt: skip
    b = s["brief"]
    _align_definitions(s, out.definition_sources)
    b.update(out.model_dump(exclude={"definition_sources"}))
    b["version"] = b["version"] or 1
    b["markdown"] = render.brief_markdown(s)
    b["index"] = {r["id"]: {"status": r["status"], "text": r["text"]} for r in s["requirements"]}
    return f"Wrote brief v{b['version']}."


def s18_checker(s: State, em: Emitter) -> str:
    rounds = s["client_rounds"]
    legacy_review = s.get("baseline") and rounds and "settled_count" not in rounds[-1]
    # The last submitted packet of a persisted run may predate the coverage requirement.
    upper = len(s["questions"]) if legacy_review else None
    s["qa"]["checks"] = rules.package_checks(s, 0, upper, get_settings().max_retries)
    failed = [c for c in s["qa"]["checks"] if not c["passed"]]
    if failed:
        return f"{plural(len(failed), 'check')} failed. {failed[0]['label']}: {failed[0]['detail']}"
    return f"All {len(s['qa']['checks'])} checks passed."


def s19_verifier(s: State, em: Emitter) -> str:
    qa = s["qa"]
    reviewed = [
        {"name": c["name"], "features": c["features"]}
        for c in s["research"]["competitors"]
        if c.get("access") != "blocked" and "features" in c
    ]
    answers = s["grill"]["log"]
    checks = qa["checks"]
    if efficient(s):
        answers = [{k: e.get(k) for k in ("qid", "question", "action", "answer", "has_authority")} for e in answers]
        checks = [c if not c["passed"] else {"id": c["id"], "passed": True} for c in checks]
    evidence_state = s
    if s.get("baseline") and any("decision" not in q for p in s["client_rounds"] for q in p["questions"]):
        # Read legacy decision evidence without modifying the already approved revision or its digest.
        evidence_state = {**s, "client_rounds": copy.deepcopy(s["client_rounds"])}
        rules.restore_client_decisions(evidence_state)
    records = rules.client_answer_records(evidence_state)
    decisions = {d["id"]: d for d in [*s["decisions"], *rules.archived_decisions(evidence_state)]}
    unproved = set(rules.ungrounded(s) + rules.unlinked_internal(s))
    requirements = []
    for r, item in zip(s["requirements"], slim(s["requirements"]), strict=True):
        origin = r.get("origin") if r["status"] == "approved_scope" else r["status"]
        client_answer = rules.linked_client_answer(r, records)
        item.pop("has_authority", None)
        item.pop("grill_ref", None)
        item.update(origin=origin, evidence=r.get("evidence", []), approval=r.get("approval"))
        if origin == "client_confirmed" and r["id"] not in unproved:
            item["authority_basis"] = "client_answer" if client_answer else "client_source"
            if client_answer:
                item["client_answer"] = client_answer
        elif origin == "internally_confirmed" and r["id"] not in unproved:
            item.update(authority_basis="authorized_pm_answer", pm_grill_ref=r["grill_ref"])
        elif origin == "suggested" and r.get("approval"):
            item["authority_basis"] = "accepted_idea"
        else:
            item["authority_basis"] = "unestablished"
            if r.get("grill_ref"):
                item["pm_grill_ref"] = r["grill_ref"]
        requirements.append(item)
    out = ask(
        s, "verifier", schemas.VerifyOut,
        {"stage": "post_client" if s.get("baseline") else "pre_client",
         "requirements": requirements, "open_gaps": [g["id"] for g in open_gaps(s)],
         "brief": s["brief"]["markdown"], "questions": s["questions"], "checks": checks,
         "source": source_text(s), "reviewed": reviewed, "pm_grill_history": answers,
         "shared_evidence": (s["research"].get("synthesis") or {}).get("shared_evidence", {}),
         "differentiation": [i["title"] for i in s["innovation"]["ideas"]
                             if i.get("bucket")=="differentiate" and i.get("status")=="suggested"],
         "client_answers": records, "decisions": list(decisions.values()), "baseline": s.get("baseline")},
    )  # fmt: skip
    issues = [i.model_dump() for i in out.issues]
    for check in qa["checks"]:
        message = f"{check['label']}. {check['detail']}".strip()
        issue = {"step": check["step"], "message": message}
        if not check["passed"] and issue not in issues:
            issues.append(issue)
    # Fixed checks always win: a model cannot pass a brief that failed one.
    qa["passed"] = bool(qa["checks"]) and out.passed and not issues and all(c["passed"] for c in qa["checks"])
    qa["verified_brief"] = rules.artifact_digest(s) if qa["passed"] else None
    qa["issues"] = [] if qa["passed"] else issues
    report("brief.qa", passed=qa["passed"], issue_count=len(qa["issues"]))
    qa["feedback"], qa["next"] = {}, None
    if qa["passed"]:
        if qa.get("repair_history"):
            qa["repair_history"][-1].setdefault("verified_at_version", s["brief"]["version"])
        qa.pop("stalled", None)
        qa.pop("previous_failure", None)
        return "The brief is ready for your review."
    for i in issues:
        qa["feedback"].setdefault(str(i["step"]), []).append(i["message"])
    signature = sorted({f"{i['step']}:{rules.normalize(i['message'])}" for i in issues})
    repeated = bool(signature) and signature == qa.get("previous_failure")
    external = [c["id"] for c in qa["checks"] if not c["passed"] and c["id"] in {"evidence", "flows", "palette"}]
    qa["stalled"] = repeated or bool(external)
    qa.setdefault("repair_history", []).append(
        {
            "version": s["brief"]["version"],
            "issues": issues,
            "targets": sorted(qa["feedback"]),
            "dependency": "research" if external else "review" if repeated else "repair",
        }
    )
    report(
        "brief.repair",
        stage="baseline" if s.get("baseline") else "draft",
        repeated=repeated,
        targets=sorted(qa["feedback"]),
    )
    qa["previous_failure"] = signature
    qa["next"] = min((i["step"] for i in issues), default=17)
    return f"Sent back: {issues[0]['message']}" if issues else "Sent back for another draft."


# ---------- Client Lounge ----------


def _approve_idea(s: State, idea: dict[str, Any], who: str, response: str) -> None:
    approval = {"by": who, "at": now(), "response": response}
    idea.update(status="accepted", approval=approval)
    add_requirement(
        s,
        requirement(
            next_id(s["requirements"], "R"), f"{idea['title']}: {idea['description']}", "approved_scope",
            origin="suggested", from_idea=idea["id"], approval=approval,
            release="MVP" if idea["release"] == "Cut" else idea["release"],
        ),
    )  # fmt: skip


def s20_answer_integrator(s: State, em: Emitter) -> str:
    data = s["pending_answers"]
    rnd, who = len(s["client_rounds"]) + 1, data["respondent"]
    questions = {q["id"]: q for q in s["questions"]}
    decisions = {d["id"]: d for d in s["decisions"]}
    archived = {qid: {**decisions[q["decision_id"]], "client_question_id": qid} for qid, q in questions.items()}
    answers = [a for a in data["answers"] if a["answer"].strip() and a["question_id"] in questions]
    mapped: dict[str, schemas.AnswerMapping] = {}
    scope_changed = data["scope_changed"]
    if answers:
        history: dict[str, list[dict[str, str]]] = {}
        for previous in s["client_rounds"]:
            by_question = {q["id"]: q for q in previous["questions"]}
            for answer in previous["answers"]:
                question = by_question.get(answer["question_id"], {})
                if gap_id := question.get("gap_id"):
                    history.setdefault(gap_id, []).append({"question": question["text"], "answer": answer["answer"]})
        review = []
        requirements = {
            r["id"]: r["text"]
            for r in s["requirements"]
            if r["status"] in schemas.CONFIRMED and (r["status"] != "internally_confirmed" or r.get("has_authority"))
        }
        gap_areas = {g["id"]: g["area"] for g in s["gaps"]} if s["meta"]["llm_mode"] == "mock" else {}
        for answer in answers:
            question = questions[answer["question_id"]]
            decision = decisions[question["decision_id"]]
            review.append(
                {
                    **answer,
                    "question": question["text"],
                    "title": decision["title"],
                    "options": question.get("options", []),
                    "prior_requirement": requirements.get(decision["requirement_id"]),
                    "prior_answers": history.get(question.get("gap_id"), []),
                    **({"gap_area": gap_areas[question["gap_id"]]} if question.get("gap_id") in gap_areas else {}),
                }
            )
        out = ask(s, "answer_integrator", schemas.AnswerOut, {"answers": review})
        # Duplicate mappings are ambiguous. Archive the response without settling its gap.
        ids = [m.question_id for m in out.mappings]
        mapped = {m.question_id: m for m in out.mappings if ids.count(m.question_id) == 1}
        scope_changed = scope_changed or out.scope_changed
    settled = 0
    for a in answers:
        m, q = mapped.get(a["question_id"]), questions[a["question_id"]]
        verbatim = a["answer"]
        exact = verbatim.strip()
        doc_id = f"client-{q['id']}"
        s["source"]["documents"].append(
            {"id": doc_id, "name": f"{who}, round {rnd}", "text": f"{q['text']}\n{verbatim}"}
        )
        if not m or not who.strip() or archived[q["id"]]["gap_ids"] != ([q["gap_id"]] if q.get("gap_id") else []):
            continue
        if not m.resolves or not m.requirement.strip():
            # Record partial input against the still-open proposal without confirming the PM's guess.
            for r in s["requirements"]:
                if (
                    r["id"] == archived[q["id"]].get("requirement_id")
                    and r.get("from_gap") == q.get("gap_id")
                    and r["status"] == "proposed"
                    and not r.get("has_authority")
                ):
                    r["note"] = f"Client response (decision still open): {exact}"
                    archived[q["id"]]["partial_answer"] = doc_id
            continue
        d = decisions[q["decision_id"]]
        opts = q.get("options") or []
        if not d["gap_ids"] and d["requirement_id"] and len(opts) > 1 and exact == opts[1]:
            continue
        settled += 1
        evidence = [{"quote": exact, "source_id": doc_id}]
        area = next((g["area"] for g in s["gaps"] if g["id"] in d["gap_ids"]), "")
        candidates = [
            r
            for r in s["requirements"]
            if r["status"] in ("proposed", "assumed", "internally_confirmed")
            and (not d["gap_ids"] or r.get("from_gap") == d["gap_ids"][0])
            and (d["gap_ids"] or r["id"] == d["requirement_id"])
        ]
        target = next((r for r in candidates if r["id"] == d["requirement_id"]), None)
        if target is None and len(candidates) == 1 and not d["requirement_id"]:
            target = candidates[0]
        if target:
            agreed = (
                not d["gap_ids"]
                and d["requirement_id"]
                and (
                    (len(opts) > 0 and exact == opts[0])
                    or re.fullmatch(r"(?:yes|ja|oui|si|sí|correct|right|haan|han|हाँ|हां)[.!]?", exact, re.I)
                )
            )
            if not agreed:
                # An unauthorized recommendation cannot override the client's correction.
                if (
                    target.get("grill_ref")
                    and not target.get("has_authority")
                    and d["gap_ids"]
                    and (
                        not history.get(q.get("gap_id"))
                        or rules.normalize(m.requirement) == rules.normalize(target["text"])
                    )
                ):
                    target["text"] = exact
                else:
                    target["text"] = (
                        m.requirement if s["meta"]["llm_mode"] == "live" or not d["requirement_id"] else exact
                    )
            target.update(status="client_confirmed", evidence=evidence, note=None, has_authority=False)
        else:
            kind = "constraint" if area in ("budget", "deadline") or not d["gap_ids"] else "feature"
            target = requirement(
                next_id(s["requirements"], "R"), m.requirement, "client_confirmed", category=kind, area=area,
                evidence=evidence, from_gap=d["gap_ids"][0] if d["gap_ids"] else None,
            )  # fmt: skip
            add_requirement(s, target)
        for g in s["gaps"]:
            if g["id"] in d["gap_ids"]:
                g.update(resolved_by=target["id"], ask_client=False)
        for r in candidates:
            if r is not target and r["status"] == "proposed":
                r.update(status="assumed", note="Earlier proposal. The client response resolved the gap separately.")
        archived[q["id"]].update(requirement_id=target["id"], recommended=target["text"], settled_by=doc_id)
    ideas = {i["id"]: i for i in rules.pending_ideas(s)}
    for choice in data["idea_decisions"]:
        if idea := ideas.get(choice["idea_id"]):
            if choice["decision"] == "accept":
                _approve_idea(s, idea, who, f"Accepted in client round {rnd}")
            else:
                idea["status"] = "deferred" if choice["decision"] == "defer" else "rejected"
                idea["approval"] = {
                    "by": who,
                    "at": now(),
                    "response": f"{choice['decision']} in round {rnd}",
                }
    archived_questions = []
    for question in s["questions"]:
        decision = archived[question["id"]]
        archived_questions.append({**question, "requirement_id": decision.get("requirement_id"), "decision": decision})
    s["client_rounds"].append(
        {"round": rnd, "settled_count": settled, "at": now(), "respondent": who,
         "questions": archived_questions, "answers": data["answers"],
         "idea_decisions": data["idea_decisions"], "scope_changed": scope_changed}
    )  # fmt: skip
    s["scope_changed"], s["pending_answers"], s["questions"] = scope_changed, None, []
    s["decisions"] = []
    _reconcile_client_answers(s)
    return f"Matched {plural(settled, 'answer')} to open points."


def s21_archivist(s: State, em: Emitter) -> str:
    b, before = s["brief"], s["brief"]["index"]
    changes = []
    for r in s["requirements"]:
        old = before.get(r["id"])
        if old is None or old["status"] != r["status"] or old["text"] != r["text"]:
            changes.append(
                {"id": r["id"], "text": r["text"], "from": old["status"] if old else None, "to": r["status"],
                 "old_text": old["text"] if old and old["text"] != r["text"] else None}
            )  # fmt: skip
    if efficient(s):
        ids = ", ".join(c["id"] for c in changes)
        out = schemas.ArchiveOut(summary=f"Updated {ids}." if ids else "No requirement changes.")
    else:
        out = ask(s, "archivist", schemas.ArchiveOut, {"changes": changes})
    b["version"] += 1
    if s["scope_changed"] and s["research"]["route"] == "research":
        s["research"]["stale"] = True
    b["markdown"] = render.brief_markdown(s)
    b["index"] = {r["id"]: {"status": r["status"], "text": r["text"]} for r in s["requirements"]}
    s["changelog"].append({"version": b["version"], "at": now(), "summary": out.summary, "changes": changes})
    s["qa"]["archived_revision"] = rules.artifact_digest(s)
    return f"Saved brief v{b['version']} with {plural(len(changes), 'change')}."


def approve_baseline(s: State, payload: dict[str, Any]) -> None:
    """Gate 3. Only grounded, authorized items become approved scope."""
    who, provisional = payload["approver"], payload["action"] == "provisional"
    approval = {
        "by": who,
        "at": now(),
        "response": "Provisional baseline" if provisional else "Client baseline",
    }
    assumptions = list(payload.get("assumptions", []))
    invalid = rules.unlinked_internal(s)
    ungrounded = rules.ungrounded(s)
    for r in s["requirements"]:
        eligible = r["status"] == "client_confirmed" and r["id"] not in ungrounded
        eligible = eligible or (r["status"] == "internally_confirmed" and r["id"] not in invalid)
        if eligible:
            r.update(origin=r["status"], status="approved_scope", approval=approval)
        elif r["status"] not in ("approved_scope", "conflicting") and r["text"] not in assumptions:
            assumptions.append(r["text"])
    s["baseline"] = {
        "type": payload["action"], "approved_by": who, "at": approval["at"], "version": s["brief"]["version"],
        "assumptions": assumptions, "open_blockers": [g["id"] for g in rules.blocking_gaps(s)],
        "requirement_ids": [r["id"] for r in s["requirements"] if r["status"] == "approved_scope"],
    }  # fmt: skip
    s["brief"]["markdown"] = render.brief_markdown(s)


# ---------- Dev Handoff Bay ----------


def baseline_items(s: State) -> list[dict[str, Any]]:
    if not s["baseline"]:
        raise rules.RuleViolation("The PRD needs an approved baseline")
    ids = set(s["baseline"]["requirement_ids"])
    return [r for r in s["requirements"] if r["id"] in ids and r["status"] == "approved_scope"]


def s22_prd(s: State, em: Emitter) -> str:
    items = baseline_items(s)
    excluded = [
        i["title"]
        for i in s["innovation"]["ideas"]
        if i["status"] in ("deferred", "rejected", "suggested") and i.get("bucket") != "avoid"
    ]
    request = next((d["text"] for d in s["source"]["documents"] if d["id"] == "request"), "")[:2000]
    feedback = s["qa"]["feedback"].get("22", [])
    out = ask(
        s, "prd_composer", schemas.PrdOut,
        {"title": s["meta"]["title"], "request": request, "requirements": slim(items), "excluded": excluded,
         "language": s["meta"]["language"],
         **({"feedback": feedback, "previous_prd": {k: v for k, v in s["prd"].items() if k != "markdown"}}
            if feedback and s["prd"] else {})},
    )  # fmt: skip
    s["prd"] = out.model_dump()
    s["prd"]["markdown"] = render.prd_markdown(s)
    if feedback:
        _invalidate_handoff(s)
        s["qa"]["feedback"].pop("22", None)
    return f"Wrote the PRD from {plural(len(items), 'approved item')}."


def _apply_slice_repair(s: State, repair: schemas.SliceRepairOut) -> list[dict[str, Any]]:
    original = s["slices"]
    if len({x["id"] for x in original}) != len(original):
        if repair == schemas.SliceRepairOut():
            return original  # Preserve both records for the handoff DAG check.
        raise RecoverableError("Cannot apply a repair to duplicate slice IDs. Resolve the ambiguity first.")
    previous = rules.approved_ids(s, None) & {trace for x in original for trace in x["traces"]}
    current = {x["id"]: x for x in original}
    updates = {x.id: x.model_dump(exclude_unset=True) for x in repair.slices}
    removed = set(repair.remove_slices)
    if (
        len(updates) != len(repair.slices)
        or not removed <= current.keys()
        or removed & updates.keys()
        or not (repair.remove_acceptance.keys() | repair.remove_traces.keys()) <= (current.keys() - removed)
    ):
        raise RecoverableError("Backlog repair refers to invalid or conflicting slice IDs. Retry this station.")
    retained_ids = current.keys() - removed
    slices = []
    for sid, old in current.items():
        if sid in removed:
            continue
        if sid not in updates and sid not in repair.remove_acceptance and sid not in repair.remove_traces:
            slices.append(old)
            continue
        patch = updates.pop(sid, {})
        updated = {**old, **patch}
        for field, removals in (("acceptance", repair.remove_acceptance), ("traces", repair.remove_traces)):
            delete = set(removals.get(sid, []))
            if not delete <= set(old[field]):
                raise RecoverableError("Backlog repair refers to missing criteria or traces. Retry this station.")
            updated[field] = list(dict.fromkeys([v for v in old[field] if v not in delete] + patch.get(field, [])))
        # A new dependency contradicts an already independent fixture-backed tracer.
        # Keep the old empty list and send the whole patch through independent QA.
        if (
            old is original[0]
            and old["tracer"]
            and updated["tracer"]
            and not old["depends_on"]
            and updated["depends_on"]
            and set(updated["depends_on"]) <= retained_ids - {sid}
            and old["acceptance"]
            and updated["acceptance"]
            and all(acceptance.seeded(case, retained_ids) for case in old["acceptance"] + updated["acceptance"])
        ):
            updated["depends_on"] = []
        slices.append(updated)
    try:
        slices.extend(schemas.Slice.model_validate(x).model_dump() for x in updates.values())
    except ValidationError as exc:
        raise RecoverableError("New backlog issues need all required slice fields.") from exc
    if lost := previous - {trace for x in slices for trace in x["traces"]}:
        raise RecoverableError(f"Backlog repair would lose approved trace coverage for {', '.join(sorted(lost))}.")
    # Repair patches cannot express list moves. Reorder only a valid DAG,
    # without silently deleting an edge or turning a cycle into a pass.
    pending = sorted(slices, key=lambda x: not x["tracer"])
    ordered: list[State] = []
    done: set[str] = set()
    while pending:
        ready = next((x for x in pending if set(x["depends_on"]) <= done), None)
        if ready is None:
            return slices
        pending.remove(ready)
        ordered.append(ready)
        done.add(ready["id"])
    return ordered


def _handoff_requirements(s: State) -> list[State]:
    return [{k: r[k] for k in ("id", "text", "release", "category", "area")} for r in baseline_items(s)]


def _failed_backlog_checks(s: State, findings: dict[str, list[str]]) -> list[State]:
    checks = rules.handoff_checks(s, get_thresholds()["slices"]["min_layers"], findings=findings)
    return [c for c in checks if not c["passed"]]


def _finding_text(check: State) -> str:
    return f"{check['label']}. {check['detail']}"


def _mentioned_ids(note: str, ids: set[str]) -> set[str]:
    return {sid for sid in ids if re.search(rf"(?<![\w-]){re.escape(sid)}(?![\w-])", note, re.I)}


def _finding_targets(note: str, slices: list[State]) -> set[str]:
    issue_ids = _mentioned_ids(note, {x["id"] for x in slices})
    traces = _mentioned_ids(note, {rid for x in slices for rid in x["traces"]})
    return issue_ids | {x["id"] for x in slices if traces.intersection(x["traces"])}


def _finding_has_change(note: str, before: dict[str, State], after: dict[str, State], changed: set[str]) -> bool:
    # A named slice scopes the evidence check to that slice. Requirement IDs
    # extend repair targeting when a combined deterministic finding names both.
    targets = _mentioned_ids(note, set(before)) or _finding_targets(note, list(before.values())) or changed
    for sid in targets & changed:
        old, new = before.get(sid), after.get(sid)
        if old is None or new is None:
            return True
        added = set(new["acceptance"]) - set(old["acceptance"])
        if re.search(r"\bduplicat\w*\b", note, re.I):
            if set(old["acceptance"]) - set(new["acceptance"]) or len(new["acceptance"]) < len(old["acceptance"]):
                return True
            continue
        if re.search(r"\b(?:depend\w*|prerequisite|edge|order)\b", note, re.I):
            if old["depends_on"] != new["depends_on"] or added:
                return True
            continue
        if re.search(r"\b(?:deni\w*|deny|block\w*|reject\w*|forbid\w*)\b", note, re.I):
            added = {case for case in added if acceptance._DENY.search(case.casefold().partition("then")[2])}
        if re.search(r"\b(?:authenticated|signed.in)\b", note, re.I):
            added = {
                case
                for case in added
                if re.search(r"\b(?:authenticated|signed.in|logged.in)\b", case.casefold().partition("when")[0])
            }
        if added or (
            re.search(r"\b(?:trace\w*|layers?|title|goal)\b", note, re.I)
            and any(old[k] != new[k] for k in ("traces", "layers", "title", "goal"))
        ):
            return True
    return False


def _repair_backlog(s: State) -> str:
    qa, original = s["qa"], s["slices"]
    normalized = [
        {**item, "acceptance": schemas.normalize_acceptance_scenarios(item["acceptance"])} for item in original
    ]
    if normalized != original:
        original = normalized
        s["slices"] = normalized
        _invalidate_handoff(s)
    previous: dict[str, list[str]] = {}
    failed = _failed_backlog_checks(s, previous)
    previous_findings = qa.get("handoff") or qa.get("last_handoff_findings", [])
    generated = {_finding_text(c) for c in previous_findings if not c["passed"] and "label" in c}
    review_findings = qa.get("pending_backlog_review", qa.get("implementation_issues", []))
    awaiting_edits = qa.get("unaddressed_backlog_review", review_findings)
    notes = [
        n
        for n in qa["feedback"].get("23", [])
        if n not in generated
        and n not in review_findings
        and not (n.startswith("Every issue has Given/When/Then criteria.") and "acceptance" not in n)
    ]
    feedback = list(dict.fromkeys([*map(_finding_text, failed), *awaiting_edits, *notes]))
    if not feedback:
        return "Kept the existing issues for independent handoff review."

    # Repair list order without changing any edge. Exact duplicate cases add no coverage.
    deduplicated_slices = [
        x
        if len(set(x["acceptance"])) == len(x["acceptance"])
        else {**x, "acceptance": list(dict.fromkeys(x["acceptance"]))}
        for x in original
    ]
    candidate = {**s, "slices": deduplicated_slices}
    candidate["slices"] = _apply_slice_repair(candidate, schemas.SliceRepairOut())
    local_failed = _failed_backlog_checks(candidate, previous) if candidate["slices"] != original else failed
    before = {x["id"]: x for x in original}
    after_local = {x["id"]: x for x in candidate["slices"]}
    deduplicated_ids = {sid for sid in before if before[sid] != after_local[sid]}
    awaiting_edits = [n for n in awaiting_edits if not _finding_has_change(n, before, after_local, deduplicated_ids)]
    feedback = list(dict.fromkeys([*map(_finding_text, local_failed), *awaiting_edits, *notes]))
    rejected = ""
    tracer_conflict = False
    if feedback:
        slices = candidate["slices"]
        ids = {x["id"] for x in slices}
        affected = set()
        for note in feedback:
            targets = _finding_targets(note, slices)
            if not targets:
                if re.search(r"\bnot covered:\s*R\d+", note, re.I):
                    # A new slice can cover these missing traces. Existing slices
                    # remain available as context without becoming repair targets.
                    continue
                affected = ids
                break
            affected.update(targets)
        repair = ask(
            s, "slice_repair", schemas.SliceRepairOut,
            {"requirements": _handoff_requirements(s), "feedback": feedback,
             "existing_slices": [x for x in slices if x["id"] in affected],
             "other_slices": [{k: x[k] for k in ("id", "title", "traces", "depends_on")}
                              for x in slices if x["id"] not in affected],
             "tracer_contract": {"depends_on": [], "position": 0}},
        )  # fmt: skip
        revised = _apply_slice_repair(candidate, repair)
        before_by_id = {x["id"]: x for x in slices}
        after_by_id = {x["id"]: x for x in revised}
        first = slices[0]
        tracer_conflict = any(
            patch.id == first["id"]
            and patch.depends_on
            and not first["depends_on"]
            and patch.id in after_by_id
            and not after_by_id[patch.id]["depends_on"]
            and first["tracer"]
            for patch in repair.slices
        )
        positions = {x["id"]: i for i, x in enumerate(slices)}
        lost_valid_edges = {
            (sid, edge)
            for sid in ids & after_by_id.keys()
            for edge in set(before_by_id[sid]["depends_on"]) - set(after_by_id[sid]["depends_on"])
            if edge in positions and positions[edge] < positions[sid] and edge in after_by_id
        }
        dependency_feedback = [
            n for n in feedback if re.search(r"\b(?:depend\w*|edge|prerequisite|tracer|graph|order)\b", n, re.I)
        ]
        moved_traces = {rid for sid in affected - after_by_id.keys() for rid in before_by_id[sid]["traces"]}
        destinations = {
            sid
            for sid in (ids - affected) & after_by_id.keys()
            if (added := set(after_by_id[sid]["traces"]) - set(before_by_id[sid]["traces"]))
            and added <= moved_traces
            and after_by_id[sid]["acceptance"][: len(before_by_id[sid]["acceptance"])]
            == before_by_id[sid]["acceptance"]
            and all(after_by_id[sid][k] == v for k, v in before_by_id[sid].items() if k not in ("traces", "acceptance"))
        }
        if any(before_by_id[sid] != after_by_id.get(sid) for sid in ids - affected - destinations):
            rejected = "Patch altered issues outside the affected scope."
        elif any(
            not any(sid in _finding_targets(n, slices) for n in dependency_feedback) for sid, _ in lost_valid_edges
        ):
            rejected = "Patch dropped an existing dependency without a corresponding finding."
        else:
            revised_findings: dict[str, list[str]] = {}
            remaining = _failed_backlog_checks({**s, "slices": revised}, revised_findings)
            regressions = {key for key, defects in revised_findings.items() if set(defects) - set(previous[key])}
            if regressions:
                rejected = "Patch introduced new failures. " + " ".join(
                    _finding_text(c) for c in remaining if c["id"] in regressions
                )
            else:
                candidate["slices"] = revised
                local_failed = remaining

    _invalidate_handoff(s)
    s["slices"] = candidate["slices"]
    after = {x["id"]: x for x in s["slices"]}
    changed = {sid for sid in before.keys() | after.keys() if before.get(sid) != after.get(sid)}
    revision = rules.artifact_digest(s, final=True)
    recheck_tracer = (
        tracer_conflict and not local_failed and not rejected and qa.get("tracer_conflict_review") != revision
    )
    if recheck_tracer:
        qa["tracer_conflict_review"] = revision
        # The merge proved the fixture-backed tracer needs no suggested edge.
        # An independent review still has to verify the actual business path.
        awaiting_edits = [n for n in awaiting_edits if not re.search(r"\b(?:depend\w*|prerequisite|edge)\b", n, re.I)]
    qa["pending_backlog_review"] = review_findings
    qa["unaddressed_backlog_review"] = [n for n in awaiting_edits if not _finding_has_change(n, before, after, changed)]
    qa["feedback"]["23"] = list(
        dict.fromkeys([*map(_finding_text, local_failed), *qa["unaddressed_backlog_review"], *notes])
    )
    if s["slices"] == original and not recheck_tracer:
        qa["repair_stall"] = rejected or "The patch made no change to the affected issues."
    if rejected and not qa.get("repair_stall"):
        qa["feedback"]["23"].append(rejected)
    return f"Checked the patch. {len(local_failed)} deterministic checks still fail."


def s23_slicer(s: State, em: Emitter) -> str:
    live = s["meta"]["llm_mode"] == "live"
    if s["slices"] and live:
        return _repair_backlog(s)
    items = [r for r in baseline_items(s) if r["release"] == "MVP"]
    inputs = {
        "requirements": [r for r in _handoff_requirements(s) if r["release"] == "MVP"] if live else slim(items),
        "prd": {k: v for k, v in s["prd"].items() if k != "markdown"},
        "feedback": s["qa"]["feedback"].get("23", []),
    }
    if live:
        inputs["prd"] = {k: s["prd"][k] for k in ("problem", "non_goals") if k in s["prd"]}
    out = ask(s, "slicer", schemas.SliceOut, inputs)
    slices = [x.model_dump() for x in out.slices]
    if "horizontal_slice" in s["meta"]["options"].get("inject", []) and not s["qa"]["feedback"].get("23"):
        slices.append(
            schemas.Slice(
                id=f"S{len(slices)}", title="Build the DB", goal="Create all tables.", layers=["data"],
                traces=slices[0]["traces"][:1], depends_on=["S0"],
                acceptance=["Given a database, when it is built, then the tables exist."],
            ).model_dump()
        )  # fmt: skip
    s["slices"] = slices
    _invalidate_handoff(s)
    return f"Cut {plural(len(slices), 'issue')} for independent review."


def _invalidate_handoff(s: State) -> None:
    if findings := [c for c in s["qa"]["handoff"] if not c["passed"]]:
        s["qa"]["last_handoff_findings"] = findings
    s["qa"].update(handoff=[], handoff_comment="", handoff_override=False)
    for key in ("verified_final", "implementation_issues", "prd_issues", "handoff_override_record", "repair_stall"):
        s["qa"].pop(key, None)


def _review(
    s: State, checks: list[State], parts: dict[str, schemas.ImplementationReview] | None
) -> schemas.ImplementationReview:
    common = {
        "requirements": _handoff_requirements(s),
        "language": s["meta"]["language"],
    }
    prd = {"prd": {k: v for k, v in s["prd"].items() if k != "markdown"}}
    backlog = {
        "slices": [{k: v for k, v in x.items() if v != []} for x in s["slices"]],
        "checks": {c["id"]: c["passed"] for c in checks},
    }
    if known := s["qa"].get("pending_backlog_review"):
        backlog["previous_findings"] = known
    key = hashlib.sha256(json.dumps({**common, **prd}, sort_keys=True).encode()).hexdigest()
    cached = s["qa"].get("prd_review", {})
    if cached.get("key") == key:
        if parts is None:
            parts = {}
        parts.setdefault("prd", schemas.ImplementationReview.model_validate(cached["review"]))

    if parts is None:
        review = ask(s, "implementation_review", schemas.ImplementationReview, {**common, **prd, **backlog})
        prd_review = schemas.ImplementationReview(comment="PRD reviewed.", issues=[], prd_issues=review.prd_issues)
    else:
        # Keep all approved text in each part and all cross-slice relationships together.
        for name, data in (("prd", prd), ("backlog", backlog)):
            if name not in parts:
                report("handoff.review_part", part=name)
                parts[name] = ask(
                    s, "implementation_review", schemas.ImplementationReview, {**common, **data, "review_part": name}
                )
        prd_review = parts["prd"]
        review = schemas.ImplementationReview(
            comment=" ".join(r.comment for r in parts.values()),
            issues=[issue for r in parts.values() for issue in r.issues],
            prd_issues=[issue for r in parts.values() for issue in r.prd_issues],
        )
    if not prd_review.issues and not prd_review.prd_issues and not review.prd_issues:
        s["qa"]["prd_review"] = {"key": key, "review": prd_review.model_dump()}
    return review


def s24_handoff_qa(s: State, em: Emitter, parts: dict[str, schemas.ImplementationReview] | None = None) -> str:
    checks = rules.handoff_checks(s, get_thresholds()["slices"]["min_layers"])
    if s["meta"]["llm_mode"] == "live":
        qa = s["qa"]
        stalled = qa.get("repair_stall")
        awaiting_edits = qa.get("unaddressed_backlog_review", [])
        if stalled or awaiting_edits or any(not c["passed"] for c in checks):
            # Keep open independent findings across preflight-only visits.
            outstanding = qa.get("pending_backlog_review", qa.get("implementation_issues", []))
            if outstanding:
                qa["pending_backlog_review"] = outstanding
            if awaiting_edits:
                checks.append(
                    rules.check(
                        "implementation",
                        "Issues implement approved behavior",
                        awaiting_edits,
                        "Still needs a targeted change:",
                        23,
                    )
                )
            if stalled:
                checks.append(rules.check("repair_progress", "Backlog patch made progress", [stalled], step=23))
            qa.pop("implementation_issues", None)
            qa.pop("prd_issues", None)
            comment = "Independent review is pending corrections to the backlog."
            report("handoff.preflight_rejected", checks=[c["id"] for c in checks if not c["passed"]])
        else:
            review = _review(s, checks, parts)
            qa.pop("pending_backlog_review", None)
            qa.pop("unaddressed_backlog_review", None)
            qa["implementation_issues"] = review.issues
            qa["prd_issues"] = review.prd_issues
            checks.append(rules.implementation_check(s))
            checks.append(rules.prd_check(s))
            comment = review.comment
    else:
        out = ask(
            s, "handoff_qa", schemas.HandoffOut,
            {"checks": checks, "slices": [{k: x[k] for k in ("id", "title", "mode")} for x in s["slices"]]},
        )  # fmt: skip
        comment = out.comment
    s["qa"]["handoff"] = checks
    s["qa"]["handoff_comment"] = comment
    report("handoff.qa", failed_count=sum(not c["passed"] for c in checks))
    failed = [c for c in checks if not c["passed"]]
    s["qa"]["verified_final"] = None if failed else rules.artifact_digest(s, final=True)
    feedback: dict[str, list[str]] = {}
    for check in failed:
        feedback.setdefault(str(check["step"]), []).append(_finding_text(check))
    s["qa"]["feedback"] = feedback
    if failed:
        return f"Sent back: {failed[0]['label']}. {failed[0]['detail']}"
    return f"Coverage is {round(rules.coverage(s)[0] * 100)}%. The backlog is ready."


STATIONS: dict[int, StationFn] = {
    1: s1_intake, 2: s2_extractor, 3: s3_gap_analyst, 5: s5_integrator, 6: s6_router, 7: s7_sanitizer,
    8: s8_scout, 10: s10_synthesizer, 11: s11_abstractor, 12: s12_ideator, 13: s13_critic, 14: s14_originality,
    15: s15_merger, 16: s16_question_strategist, 17: s17_writer, 18: s18_checker, 19: s19_verifier,
    20: s20_answer_integrator, 21: s21_archivist, 22: s22_prd, 23: s23_slicer, 24: s24_handoff_qa,
}  # fmt: skip
