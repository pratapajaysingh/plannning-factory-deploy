"""Golden rules enforced in code. Nothing in this file calls a model."""

import hashlib
import json
import re
import unicodedata
from typing import Any
from urllib.parse import urlparse

from . import acceptance, capabilities
from .schemas import CONFIRMED, REFERENCE_ONLY

State = dict[str, Any]
_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " "})


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_QUOTES)
    return re.sub(r"\s+", " ", text).strip().casefold()


def quote_in_source(state: State, quote: str, source_id: str) -> bool:
    """A quote counts only when its words appear, in order, in the document it points to."""
    needle = normalize(quote)
    if not needle:
        return False
    return any(needle in normalize(doc["text"]) for doc in state["source"]["documents"] if doc["id"] == source_id)


def is_grounded(state: State, req: dict[str, Any]) -> bool:
    evidence = req.get("evidence") or []
    return bool(evidence) and all(quote_in_source(state, e["quote"], e["source_id"]) for e in evidence)


def client_answer_records(state: State) -> dict[str, dict[str, Any]]:
    records = {}
    for packet in state["client_rounds"]:
        questions = {q["id"]: q for q in packet["questions"]}
        for answer in packet["answers"]:
            if (question := questions.get(answer["question_id"])) and answer["answer"].strip():
                records[f"client-{question['id']}"] = {
                    "round": packet["round"],
                    "respondent": packet["respondent"],
                    "question": {k: v for k, v in question.items() if k != "decision"},
                    "answer": answer["answer"],
                }
    return records


def archived_decisions(state: State) -> list[dict[str, Any]]:
    return [d for packet in state["client_rounds"] for q in packet["questions"] if (d := q.get("decision"))]


def _decision_matches_question(
    decision: dict[str, Any], question: dict[str, Any], gaps: set[str], reqs: dict[str, dict[str, Any]]
) -> bool:
    gid, rid = question.get("gap_id"), decision.get("requirement_id")
    return (
        decision.get("gap_ids") == ([gid] if gid else [])
        and (gid is None or gid in gaps)
        and (rid is None or (rid in reqs and (gid is None or reqs[rid].get("from_gap") == gid)))
    )


def restore_client_decisions(state: State) -> None:
    """Restore packet links from their snapshot or exact client evidence."""
    records = client_answer_records(state)
    known_gaps = {g["id"] for g in state["gaps"]}
    reqs = {r["id"]: r for r in state["requirements"]}
    used: set[str] = set()
    reserved = [*state["decisions"], *archived_decisions(state)]
    for packet in state["client_rounds"]:
        for q in packet["questions"]:
            if (d := q.get("decision")) and _decision_matches_question(d, q, known_gaps, reqs):
                if d["id"] in used:
                    d["id"] = next_id(reserved, "D")
                    reserved.append(d)
                used.add(d["id"])
                q.update(decision_id=d["id"], requirement_id=d.get("requirement_id"))
                continue
            source_id = f"client-{q['id']}"
            record = records.get(source_id)
            answer = record["answer"].strip() if record and record["respondent"].strip() else ""
            gid = q.get("gap_id")
            targets = [
                r
                for r in state["requirements"]
                if "client_confirmed" in (r["status"], r.get("origin"))
                and (r.get("from_gap") == gid or (gid is None and q.get("requirement_id") == r["id"]))
                and (gid is None or gid in known_gaps)
                and any(e["source_id"] == source_id and e["quote"].strip() == answer for e in r.get("evidence", []))
            ]
            if len(targets) != 1 or not quote_in_source(state, answer, source_id):
                if "decision" not in q:  # A legacy packet may only contain a stale pointer.
                    q.update(decision_id=None, decision=None)
                continue
            target = targets[0]
            did = q.get("decision_id")
            if not did or did in used:
                did = next_id(reserved, "D")
            decision = {
                "id": did,
                "client_question_id": q["id"],
                "title": q.get("text", target["text"]),
                "options": q.get("options", []),
                "gap_ids": [gid] if gid else [],
                "requirement_id": target["id"],
                "recommended": target["text"],
                "settled_by": source_id,
            }
            q.update(decision_id=did, requirement_id=target["id"], decision=decision)
            used.add(did)
            reserved.append(decision)


def linked_client_answer(req: dict[str, Any], records: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    for evidence in req.get("evidence") or []:
        record = records.get(evidence["source_id"])
        if record and record["respondent"].strip() and record["answer"].strip() == evidence["quote"].strip():
            question = record["question"]
            if target := question.get("requirement_id"):
                if target == req["id"] and question.get("gap_id") in (None, req.get("from_gap")):
                    return record
            elif question.get("gap_id") == req.get("from_gap"):
                return record
    return None


def ungrounded(state: State) -> list[str]:
    """Items that claim to come from the client without a matching quote (also after approval)."""
    records = client_answer_records(state)
    return [
        r["id"]
        for r in state["requirements"]
        if "client_confirmed" in (r["status"], r.get("origin"))
        and (
            not is_grounded(state, r)
            or (
                (r.get("from_gap") or any(e["source_id"].startswith("client-") for e in r["evidence"]))
                and not linked_client_answer(r, records)
            )
        )
    ]


def unlinked_internal(state: State) -> list[str]:
    refs = {
        entry["qid"]: entry.get("gap_id")
        for entry in state["grill"]["log"]
        if entry.get("action") == "answer" and entry.get("has_authority") and entry.get("answer")
    }
    return [
        r["id"]
        for r in state["requirements"]
        if "internally_confirmed" in (r["status"], r.get("origin"))
        and (not r.get("has_authority") or not r.get("from_gap") or refs.get(r.get("grill_ref")) != r.get("from_gap"))
    ]


def misplaced_reference(state: State) -> list[str]:
    """Market evidence or suggestions sitting in the confirmed set without an approval record."""
    bad = []
    for r in state["requirements"]:
        if r["status"] in REFERENCE_ONLY:
            bad.append(r["id"])
        elif r["status"] in CONFIRMED and r.get("origin") in REFERENCE_ONLY:
            a = r.get("approval") or {}
            if not (r["status"] == "approved_scope" and a.get("by") and a.get("at") and a.get("response")):
                bad.append(r["id"])
    return bad


class RuleViolation(ValueError):
    pass


def add_requirement(state: State, req: dict[str, Any]) -> dict[str, Any]:
    """The only way stations add requirements. Refuses items that break the golden rules."""
    status = req["status"]
    if status in REFERENCE_ONLY:
        raise RuleViolation(f"{status} items can never be requirements")
    if status == "client_confirmed" and not is_grounded(state, req):
        raise RuleViolation("client_confirmed needs a quote found in the source text")
    if status == "internally_confirmed" and unlinked_internal({**state, "requirements": [req]}):
        raise RuleViolation("internally_confirmed needs a grill-session link")
    if status == "approved_scope" and not (req.get("approval") or {}).get("response"):
        raise RuleViolation("approved_scope needs an approval record")
    state["requirements"].append(req)
    return req


def next_id(items: list[dict[str, Any]], prefix: str) -> str:
    nums = [int(i["id"][len(prefix) :]) for i in items if re.fullmatch(rf"{prefix}\d+", i["id"])]
    return f"{prefix}{max(nums, default=0) + 1}"


def pending_ideas(state: State) -> list[dict[str, Any]]:
    return [
        idea
        for idea in state["innovation"]["ideas"]
        if idea["status"] == "suggested" and idea["release"] != "Cut" and idea["bucket"] != "avoid"
    ]


def idea_summary(state: State) -> dict[str, Any]:
    innovation = state["innovation"]
    ideas = innovation["ideas"]
    pending = len(pending_ideas(state))
    total = len(ideas)
    if pending:
        status = "pending"
        message = f"{pending} of {total} ideas await client review."
    elif total:
        status = "evaluated"
        message = f"{total} evaluated {'idea' if total == 1 else 'ideas'}. No pending client suggestions."
    elif innovation.get("originality_report") or "bucket_notes" in innovation:
        status, message = "none_generated", "The Idea Studio found no eligible ideas."
    else:
        status, message = "not_run", "The Idea Studio has not generated ideas for this run."
    return {
        "status": status,
        "message": message,
        "generated": total,
        "pending": pending,
        "bucket_notes": innovation.get("bucket_notes", {}),
    }


def open_gaps(state: State) -> list[dict[str, Any]]:
    return [g for g in state["gaps"] if not g.get("resolved_by")]


def blocking_gaps(state: State) -> list[dict[str, Any]]:
    return [g for g in open_gaps(state) if g["blocking"]]


# ---------- Station 7: sanitizer ----------

_REDACT = [
    re.compile(r"https?://\S+|www\.\S+", re.I),
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
    re.compile(r"\b(?:nvapi-|sk|pk|tvly|ghp|gho|xox[bap]|AKIA)[-_A-Za-z0-9]{8,}\b"),
    re.compile(r"(?:[$€£₹]\s?\d[\d,.]*\s?(?:k|m|million|lakh|crore)?)", re.I),
    re.compile(r"\+?\d[\d\s().-]{7,}\d"),
]


def sanitize_query(query: str, private_terms: list[str]) -> str:
    """Strip client names, contact details, amounts and secrets from a search query."""
    for pattern in _REDACT:
        query = pattern.sub(" ", query)
    for term in sorted({t.strip() for t in private_terms if len(t.strip()) > 1}, key=len, reverse=True):
        query = re.sub(rf"(?<!\w){re.escape(term)}(?!\w)", " ", query, flags=re.I)
    return re.sub(r"\s+", " ", query).strip(" ,.;:-")[:160]


# ---------- Station 6: router ----------


def route_research(state: State, enabled: bool, min_confidence: float) -> tuple[str, str]:
    option = state["meta"]["options"]["research"]
    if not enabled:
        return "skip", "Research is switched off in the settings."
    if option == "off":
        return "skip", "Research was turned off for this run."
    if option == "auto" and state["meta"]["confidence"] < min_confidence:
        return "skip", "The product category is not clear enough to research."
    return "research", "The product category is clear, so research can help."


# ---------- Stations 18 and 24 ----------

_MARKET_CLAIM = re.compile(
    r"\b(competitors?|market (?:leader|research|evidence|gap)|other apps|rivals?|industry standard)\b", re.I
)


def check(cid: str, label: str, bad: list[str] | bool, detail: str = "", step: int = 15) -> dict[str, Any]:
    passed = not bad
    if isinstance(bad, list) and bad:
        detail = f"{detail} {', '.join(bad)}".strip()
    return {"id": cid, "label": label, "passed": passed, "detail": "" if passed else detail, "step": step}


def question_problems(questions: list[dict[str, Any]], state: State, lo: int, hi: int | None) -> list[str]:
    problems = []
    available = len({d["id"] for d in state["decisions"]})
    if hi is not None and (len(questions) > hi or len(questions) < min(lo, available)):
        problems.append(f"{len(questions)} questions, expected {min(lo, available)} to {hi}")
    if hi is None:
        expected = {d["id"] for d in state["decisions"]}
        linked = [q.get("decision_id") for q in questions]
        if set(linked) != expected or len(linked) != available:
            problems.append("each unresolved decision needs exactly one question")
    texts = [normalize(q["text"]) for q in questions]
    if not all(texts):
        problems.append("a question is empty")
    if len(set(texts)) != len(texts):
        problems.append("the same question appears twice")
    known = {d["id"] for d in state["decisions"]} | {g["id"] for g in state["gaps"]}
    problems += [
        f"{q['id']} is not linked to a gap or decision"
        for q in questions
        if not ({q.get("gap_id"), q.get("decision_id")} & known)
    ]
    return problems


def glossary_violations(narrative: str, glossary: list[dict[str, Any]]) -> list[str]:
    """An alias is allowed only inside a complete occurrence of its own preferred term."""
    text = normalize(narrative)
    violations = []
    for entry in glossary:
        term = normalize(entry["term"])
        spans = [m.span() for m in re.finditer(rf"(?<!\w){re.escape(term)}(?!\w)", text)] if term else []
        for word in entry.get("avoid", []):
            alias = normalize(word)
            if not alias:
                continue
            for match in re.finditer(rf"(?<!\w){re.escape(alias)}(?!\w)", text):
                if not any(start <= match.start() and match.end() <= end for start, end in spans):
                    violations.append(word)
                    break
    return violations


def research_summary(products: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"- {c['name']}: {', '.join(c.get('features', [])) or 'No verified features'}"
        for c in products
        if c.get("access") != "blocked"
    )


def decision_errors(state: State) -> list[str]:
    gaps = {g["id"]: g for g in state["gaps"]}
    reqs = {r["id"]: r for r in state["requirements"]}
    errors = []
    for r in reqs.values():
        gid = r.get("from_gap")
        if r["status"] == "proposed" and (not gid or gid not in gaps or gaps[gid].get("resolved_by")):
            errors.append(f"{r['id']} needs an open gap")
    for gid, gap in gaps.items():
        rid = gap.get("resolved_by")
        if rid and (rid not in reqs or reqs[rid]["status"] not in CONFIRMED or reqs[rid].get("from_gap") != gid):
            errors.append(f"{gid} has invalid resolution {rid}")
    archived_ids = set()
    records = client_answer_records(state)
    gap_ids = set(gaps)
    for packet in state["client_rounds"]:
        for q in packet["questions"]:
            if state.get("baseline") and "decision" not in q:  # Previously approved legacy packet.
                continue
            did, rid = q.get("decision_id"), q.get("requirement_id")
            d = q.get("decision")
            if d is None and not did:
                continue
            if (
                not d
                or not did
                or d["id"] != did
                or did in archived_ids
                or not _decision_matches_question(d, q, gap_ids, reqs)
                or d.get("requirement_id") != rid
            ):
                errors.append(f"{q['id']} has inconsistent archived decision links")
            if d and (source_id := d.get("settled_by")):
                record = records.get(source_id)
                if (
                    not rid
                    or source_id != f"client-{q['id']}"
                    or not record
                    or not record["respondent"].strip()
                    or not quote_in_source(state, record["answer"], source_id)
                ):
                    errors.append(f"{q['id']} has no client evidence for its decision")
            if did:
                archived_ids.add(did)
    if state.get("baseline"):
        baseline = state["baseline"]
        approved = {rid for rid, r in reqs.items() if r["status"] == "approved_scope"}
        ids = baseline["requirement_ids"]
        if set(ids) != approved or len(ids) != len(approved):
            errors.append("Baseline scope differs from the approved requirements")
        if baseline["type"] == "client_approved":
            errors.extend(f"{g['id']} remains blocking" for g in blocking_gaps(state))
        return errors  # The last packet is historical.
    decisions = {d["id"]: d for d in state["decisions"]}
    if len(decisions) != len(state["decisions"]):
        errors.append("duplicate decision ID")
    for did, d in decisions.items():
        if did in archived_ids:
            errors.append(f"{did} is reused from a client packet")
        rid = d.get("requirement_id")
        if rid and (
            rid not in reqs
            or reqs[rid]["status"] not in ("assumed", "proposed")
            or (d["gap_ids"] and reqs[rid].get("from_gap") not in d["gap_ids"])
        ):
            errors.append(f"{did} references an invalid proposal {rid}")
    linked = [gid for d in decisions.values() for gid in d["gap_ids"]]
    for gid in set(linked) | {g["id"] for g in open_gaps(state)}:
        if gid not in gaps or gaps[gid].get("resolved_by") or linked.count(gid) != 1:
            errors.append(f"{gid} needs exactly one open decision")
    seen = set()
    for q in state["questions"]:
        did = q.get("decision_id")
        ids = decisions.get(did, {}).get("gap_ids", [])
        if did not in decisions or did in seen or q.get("gap_id") != (ids[0] if ids else None):
            errors.append(f"{q['id']} has inconsistent decision links")
        seen.add(did)
    return errors


def _independent(rows: list[State]) -> bool:
    return len({(urlparse(r["url"]).hostname or "").removeprefix("www.").rstrip(".") for r in rows}) > 1


def citations(products: list[State], feature: str, labels: dict[str, str]) -> list[State]:
    """Recover the actual observations without assuming that their meanings match."""
    names = [normalize(c["name"]) for c in products]
    rows = []
    for c in products:
        name = c["name"]
        label = labels.get(name)
        if not normalize(name) or not label or label not in c["features"] or names.count(normalize(name)) != 1:
            continue
        url = c.get("evidence_url") or c.get("url") or ""
        if not urlparse(url).hostname or c.get("access") == "blocked" or c.get("reachable") is False:
            continue
        record = c.get("feature_evidence", {}).get(label, {})
        quote = record.get("quote", "")
        if c.get("evidence_url") or "feature_evidence" in c:
            if not capabilities.affirmative(normalize(label), normalize(quote)) or record.get("url") != url:
                continue
        elif normalize(feature) != normalize(label):
            # Legacy inventories without captures can only match literal labels.
            continue
        rows.append(dict(product=name, label=label, url=url, quote=quote))
    return rows if normalize(feature) and _independent(rows) else []


def _verified_span(feature: str, row: State, proof: State) -> bool:
    span = proof.get("span", "")
    return bool(
        proof.get("feature") == feature
        and proof.get("product") == row["product"]
        and proof.get("label") == row["label"]
        and span
        and span in row["quote"]
        and capabilities.affirmative(normalize(row["label"]), normalize(span))
        and all(proof.get(k, "").strip() and proof[k] in span for k in ("action", "resource", "outcome"))
    )


def shared_sources(
    products: list[State],
    groups: dict[str, dict[str, str]],
    proofs: list[State] | None = None,
    *,
    require_proof: bool = False,
) -> dict[str, list[State]]:
    """Require two agreeing, source-bound observations, even after independent review."""
    evidence: dict[str, list[State]] = {}
    for feature, labels in groups.items():
        contexts: dict[tuple[str, str], list[State]] = {}
        verified = []
        for row in citations(products, feature, labels):
            label = normalize(row["label"])
            if capabilities.equivalent(normalize(feature), label):
                key = capabilities.context(label, normalize(row["quote"]))
                contexts.setdefault(key, []).append(row)
            for proof in proofs or []:
                if _verified_span(feature, row, proof):
                    verified.append({**row, "proof": proof})
                    break
        if not require_proof:
            for rows in contexts.values():
                if _independent(rows):
                    evidence[feature] = rows
                    break
        if (
            feature not in evidence
            and _independent(verified)
            and not capabilities.conflict(normalize(feature), [normalize(r["label"]) for r in verified])
        ):
            evidence[feature] = verified
    return evidence


def feature_groups(products: list[State]) -> dict[str, dict[str, str]]:
    canonical: dict[str, str] = {}
    groups: dict[str, dict[str, str]] = {}
    for c in products:
        for label in c["features"]:
            key = canonical.setdefault(normalize(label), label)
            groups.setdefault(key, {})[c["name"]] = label
    return groups


def validated_sources(products: list[State], synthesis: State) -> dict[str, list[State]]:
    """Rebuild from current citations, including literal inventories from before semantic mapping."""
    stored = synthesis.get("shared_evidence", {})
    groups = feature_groups(products)
    proofs: list[State] = []
    for feature, records in stored.items():
        groups[feature] = {r.get("product"): r.get("label") for r in records}
        proofs.extend(r["proof"] for r in records if isinstance(r.get("proof"), dict))
    validated: dict[str, list[State]] = {}
    for feature, records in stored.items():
        feature_proofs = [r["proof"] for r in records if isinstance(r.get("proof"), dict)]
        rows = shared_sources(
            products,
            {feature: groups[feature]},
            feature_proofs,
            require_proof=bool(feature_proofs),
        ).get(feature)
        if rows is not None and rows == records:
            validated[feature] = rows
    for feature, rows in shared_sources(products, groups).items():
        if feature not in stored:
            validated[feature] = rows
    return validated


def idea_supported(idea: State, observations: set[str], shared: set[str], *, inventory_only: bool = False) -> bool:
    feature = idea.get("research_feature", "")
    bucket = idea.get("bucket")
    if bucket in ("adopt", "improve"):
        if feature not in (shared if bucket == "adopt" else observations):
            return False
        return inventory_only or capabilities.proposes(
            normalize(feature), normalize(idea["title"]), normalize(idea.get("description", ""))
        )
    if bucket == "differentiate":
        return not any(
            capabilities.equivalent(normalize(value).rstrip("."), normalize(label))
            for value in (idea["title"], idea.get("description", ""), feature)
            for label in observations
        )
    return True


def package_checks(state: State, lo: int, hi: int | None, max_retries: int) -> list[dict[str, Any]]:
    research, innovation, brief = state["research"], state["innovation"], state["brief"]
    ran = research["route"] == "research"
    narrative = " ".join([brief.get("summary", ""), brief.get("goal", "")])
    ideas = innovation["ideas"]
    no_evidence = [
        c["name"]
        for c in research["competitors"]
        if not (c.get("evidence_url") and c.get("reachable"))
        and not c.get("screenshot")
        and c.get("access") != "blocked"
    ]
    if state["meta"]["llm_mode"] == "live":
        for c in research["competitors"]:
            for feature in c.get("features", []):
                record = c.get("feature_evidence", {}).get(feature, {})
                if (
                    not normalize(feature)
                    or normalize(feature) not in normalize(record.get("quote", ""))
                    or record.get("url") != c.get("evidence_url")
                    or c.get("access") == "blocked"
                ):
                    no_evidence.append(f"{c['name']} / {feature}")
    synthesis = research.get("synthesis") or {}
    products = [c for c in research["competitors"] if c.get("access") != "blocked"]
    validated = validated_sources(products, synthesis) if ran else {}
    observations = {label for c in products for label in c.get("features", [])} | set(validated) if ran else set()
    shared = set(synthesis.get("table_stakes", [])) & validated.keys()
    for idea in ideas:
        if idea["status"] in ("rejected", "blocked"):
            continue
        if state["meta"]["llm_mode"] == "mock" and not idea.get("research_feature"):
            # Offline sample ideas predate research_feature and make no source attribution.
            continue
        if not idea_supported(idea, observations, shared):
            no_evidence.append(idea["id"])
    if synthesis:
        sources = {c["name"]: c.get("features", []) for c in products}
        if not ran or not products or synthesis.get("summary") != research_summary(products):
            no_evidence.append("unsupported synthesis")
        stored = synthesis.get("shared_evidence", {})
        for feature in set(synthesis.get("table_stakes", [])) | set(stored):
            if feature not in validated:
                no_evidence.append(feature)
        for row in synthesis.get("matrix", []):
            supported = {r["product"] for r in validated.get(row["feature"], [])}
            if not row["products"] or any(
                p not in supported and row["feature"] not in sources.get(p, []) for p in row["products"]
            ):
                no_evidence.append(row["feature"])
    unlabeled = [
        c["name"]
        for c in research["competitors"]
        if c.get("flow") and c.get("flow_basis") not in ("observed", "inferred")
    ]
    palettes = [
        c["name"] for c in research["competitors"] if c.get("palette") and c.get("palette_source") != "computed_css"
    ]
    banned = glossary_violations(narrative, state["glossary"])
    unapproved = [i["id"] for i in ideas if i["status"] == "accepted" and not (i.get("approval") or {}).get("response")]
    over = [k for k, v in state["qa"]["retries"].items() if v > max_retries]
    question_label = "One unique question per decision" if hi is None else f"{lo} to {hi} unique questions, each linked"
    return [
        check("links", "Decision links are consistent", decision_errors(state), "Review", 15),
        check("content", "Brief has a summary, goal and body",
              [k for k in ("summary", "goal", "markdown") if not (brief.get(k) or "").strip()], "Missing", 17),
        check("quotes", "Every client quote appears in the source", ungrounded(state), "No match for"),
        check("internal", "Every PM answer links to the grill log", unlinked_internal(state), "No link for"),
        check("reference", "Research and ideas stay out of confirmed items", misplaced_reference(state)),
        check("evidence", "Every research claim has reachable evidence", no_evidence),
        check("flows", "User flows are labeled observed or inferred", unlabeled),
        check("palette", "Color values come from the live page styles", palettes),
        check("ideas", "Every idea links to a need, pain, analogy or hypothesis",
              [i["id"] for i in ideas if not i.get("basis") or (i["basis"] != "hypothesis" and not i.get("link"))]),
        check("approval", "Accepted ideas have an approval record", unapproved),
        check("questions", question_label,
              question_problems(state["questions"], state, lo, hi), step=16),
        check("glossary", "Glossary terms are used consistently", banned, "Avoid:", step=17),
        check("market", "No market claims without research",
              not ran and bool(_MARKET_CLAIM.search(narrative)),
              "The brief talks about the market, but research was skipped.", step=17),
        check("retries", f"No loop ran more than {max_retries} retries", over),
    ]  # fmt: skip


_LAYER_ONLY = re.compile(
    r"^(?:build|set ?up|create|design|implement|write|add)\s+(?:the\s+|a\s+|all\s+)?"
    r"(?:db|database|schema|tables?|api|apis|backend|back end|frontend|front end|ui|endpoints?|models?)\b",
    re.I,
)


def find_cycle(slices: list[dict[str, Any]]) -> list[str]:
    """Kahn's algorithm. Returns the slices left in a cycle, or an empty list for a valid DAG."""
    pending = {s["id"]: set(s["depends_on"]) for s in slices}
    while ready := [sid for sid, deps in pending.items() if not deps & pending.keys()]:
        for sid in ready:
            del pending[sid]
    return sorted(pending)


def horizontal_slices(slices: list[dict[str, Any]], min_layers: int) -> list[str]:
    return [s["id"] for s in slices if len(set(s["layers"])) < min_layers or _LAYER_ONLY.match(s["title"].strip())]


NON_BUILDABLE_AREAS = frozenset({"budget", "deadline", "success", "users"})


def is_non_buildable(req: dict[str, Any]) -> bool:
    """Return True if an approved requirement is a constraint or non-buildable area."""
    return req.get("category") == "constraint" or req.get("area") in NON_BUILDABLE_AREAS


def approved_ids(state: State, release: str | None = "MVP") -> set[str]:
    return {
        r["id"]
        for r in state["requirements"]
        if r["status"] == "approved_scope" and (release is None or r["release"] == release)
    }


def required_issue_traces(state: State) -> set[str]:
    return {
        r["id"]
        for r in state["requirements"]
        if r["status"] == "approved_scope" and r["release"] == "MVP" and not is_non_buildable(r)
    }


def coverage(state: State) -> tuple[float, list[str]]:
    needed = required_issue_traces(state)
    covered = {t for s in state["slices"] for t in s["traces"]}
    missing = sorted(needed - covered)
    return (1.0 if not needed else (len(needed) - len(missing)) / len(needed)), missing


def handoff_checks(
    state: State, min_layers: int, *, findings: dict[str, list[str]] | None = None
) -> list[dict[str, Any]]:
    slices = state["slices"]
    ids = {s["id"] for s in slices}
    allowed = approved_ids(state, None)
    gwt = re.compile(r"given\b.*\bwhen\b.*\bthen\b", re.I | re.S)
    required = required_issue_traces(state)
    requirements = {r["id"]: r["text"] for r in state["requirements"] if r["id"] in required}
    lifecycle, ownership = acceptance.behavior(state, required)
    timing = acceptance.time_errors(slices, requirements)
    horizontal = horizontal_slices(slices, min_layers)
    if state["meta"]["llm_mode"] == "live":
        horizontal = list(
            dict.fromkeys([*horizontal, *(x["id"] for x in slices if not acceptance.executable_slice(x, requirements))])
        )
    results = [
        ("coverage", "Every approved MVP requirement is covered", coverage(state)[1], "Not covered:"),
        ("dag", "Dependencies have unique IDs and no loops",
         ["duplicate IDs"] if len(ids) != len(slices) else find_cycle(slices), "Invalid graph:"),
        ("dangling", "Dependencies point to real issues",
         sorted({d for s in slices for d in s["depends_on"]} - ids), "Unknown:"),
        ("vertical", "Every issue is an end-to-end slice", horizontal, "Missing an executable vertical path:"),
        ("scope", "No unapproved ideas or requirements in the issues",
         sorted({t for s in slices for t in s["traces"]} - allowed), "Not approved:"),
        ("traces", "Every issue traces to a requirement", [s["id"] for s in slices if not s["traces"]], "No trace:"),
        ("acceptance", "Every issue has Given/When/Then criteria",
         [s["id"] for s in slices if not s["acceptance"] or not all(gwt.search(a) for a in s["acceptance"])],
         "Fix criteria in"),
        ("tracer", "The first issue is a thin end-to-end path",
         acceptance.tracer_errors(slices), "Repair order and setup."),
        ("time", "Scenarios use reproducible times", timing, "Fix timing."),
        ("lifecycle", "Approved operations have observable tests", lifecycle, "Check scope."),
        ("ownership", "Restricted changes verify the actor", ownership, "Check permission."),
    ]  # fmt: skip
    if findings is not None:
        findings.update((cid, bad) for cid, _, bad, _ in results)
    return [check(cid, label, bad, detail, 23) for cid, label, bad, detail in results]


def backlog_exportable(s: State) -> bool:
    qa = s["qa"]
    if s["meta"]["llm_mode"] == "live" and (
        qa.get("handoff_override") or qa.get("verified_final") != artifact_digest(s, final=True)
    ):
        return False
    return bool(
        s["slices"] and (qa.get("handoff_override") or (qa["handoff"] and all(c["passed"] for c in qa["handoff"])))
    )


def artifact_digest(s: State, final: bool = False) -> str:
    keys = [
        "gaps",
        "decisions",
        "grill",
        "innovation",
        "source",
        "requirements",
        "glossary",
        "brief",
        "questions",
        "client_rounds",
        "baseline",
        "research",
    ]
    if final:
        keys += ["prd", "slices"]
    payload = json.dumps({k: s.get(k) for k in keys}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def implementation_check(s: State) -> dict[str, Any]:
    issues = s["qa"].get("implementation_issues", ["Missing independent review"])
    return check("implementation", "Issues implement approved behavior", issues, "Correct:", 23)


def prd_check(s: State) -> dict[str, Any]:
    return check("prd_scope", "PRD agrees with the approved baseline", s["qa"]["prd_issues"], "Correct:", 22)


def _verified_revision(s: State) -> bool:
    qa = s["qa"]
    return bool(
        qa["passed"] is True
        and not qa.get("brief_override")
        and not qa.get("handoff_override")
        and qa["checks"]
        and qa["handoff"]
        and s["baseline"]
        and s["prd"]
        and s["slices"]
        and qa.get("verified_brief") == artifact_digest(s)
        and qa.get("verified_final") == artifact_digest(s, final=True)
        and s["baseline"]["version"] == s["brief"]["version"]
        and all(c.get("passed") is True for c in qa["checks"] + qa["handoff"])
    )


def verified_handoff(s: State, layers: int) -> bool:
    """Record the complete verdict only after checking both approved digests and all results."""
    if not _verified_revision(s):
        return False
    qa = s["qa"]
    expected = handoff_checks(s, layers)
    if s["meta"]["llm_mode"] == "live":
        if qa.get("implementation_issues") != [] or qa.get("prd_issues") != []:
            return False
        expected.extend([implementation_check(s), prd_check(s)])

    receipt = {"version": 2, "digest": qa["verified_final"], "checks": expected}
    if qa["handoff"] == expected:
        qa["handoff_receipt"] = receipt
        return True
    # An abbreviated historical display must still match the full verified record.
    legacy = [c for c in expected if c["id"] not in {"time", "lifecycle", "ownership"}]
    return bool(qa.get("handoff_receipt") == receipt and qa["handoff"] == legacy)


def archived_handoff(s: State) -> bool:
    """Validate the stored v3 verdict for a completed historical export."""
    if s["meta"].get("state_version") != 3 or not _verified_revision(s):
        return False
    qa = s["qa"]
    if s["meta"]["llm_mode"] == "live":
        return (
            qa.get("implementation_issues") == []
            and implementation_check(s) in qa["handoff"]
            and ("prd_issues" not in qa or (qa["prd_issues"] == [] and prd_check(s) in qa["handoff"]))
        )
    return True
