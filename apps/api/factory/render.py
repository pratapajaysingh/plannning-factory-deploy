"""Markdown and CSV output. Confirmed lists are written by code, never by a model."""

import csv
import io
import re
from collections.abc import Callable
from datetime import datetime
from typing import Any

from .rules import backlog_exportable, idea_summary, is_non_buildable, open_gaps, pending_ideas, unlinked_internal
from .settings import get_registry

State = dict[str, Any]


def for_client(text: str) -> str:
    """The brief talks about the client. The question page talks to them."""
    return re.sub(r"^The client (want|need)s ", r"You \1 ", text)


def _quotes(req: dict[str, Any]) -> str:
    return "; ".join(f'"{e["quote"]}"' for e in req["evidence"])


def _section(title: str, lines: list[str], empty: str = "") -> list[str]:
    if not lines and not empty:
        return []
    return [f"## {title}", "", *(lines or [empty]), ""]


def brief_markdown(s: State) -> str:
    invalid = unlinked_internal(s)
    reqs = s["requirements"]
    by = lambda *st: [r for r in reqs if r["status"] in st]  # noqa: E731
    out = [
        f"# {s['meta']['title']}: project brief",
        "",
        s["brief"]["summary"],
        "",
        f"**Goal:** {s['brief']['goal']}",
        "",
    ]
    out += _section(
        "🏅 Approved scope",
        [f"- **{r['id']}** {r['text']} (approved by {r['approval']['by']})" for r in by("approved_scope")],
    )
    out += _section(
        "✅ Confirmed by the client",
        [f"- **{r['id']}** {r['text']}. Client's words: {_quotes(r)}" for r in by("client_confirmed")],
        "" if by("approved_scope") else "Nothing is confirmed yet.",
    )
    out += _section(
        "🧑‍💼 Confirmed by the project manager",
        [
            f"- **{r['id']}** {r['text']} ({r['grill_ref']}{'' if r['has_authority'] else ', needs client approval'})"
            for r in by("internally_confirmed")
            if r["id"] not in invalid
        ],
    )
    out += _section(
        "Proposals awaiting client confirmation",
        [
            f"- **{r['id']}** Proposed option (PM Grill {r.get('grill_ref')} / gap {r.get('from_gap')}): {r['text']}"
            for r in reqs
            if r["status"] == "proposed" or r["id"] in invalid
        ],
    )
    out += _section("🟡 Assumptions", [f"- **{r['id']}** {r['text']}" for r in by("assumed")])
    icon = {"ambiguous": "⚠️ Unclear", "missing": "❓ Missing", "conflicting": "❌ Conflict"}
    out += _section(
        "⚠️ ❓ Open points",
        [f"- **{g['id']}** {icon[g['kind']]}: {g['title']}. {g['why']}" for g in open_gaps(s)],
        "No open points.",
    )
    ideas = pending_ideas(s)
    out += _section(
        "💡 Suggestions, not in scope",
        [f"- **{i['id']}** {i['title']}: {i['description']} ({i['release']})" for i in ideas],
        "No new ideas to suggest for client review." if s["innovation"]["ideas"] else "No new ideas to suggest.",
    )
    synthesis = s["research"]["synthesis"]
    if s["research"]["route"] == "research" and synthesis:
        stale = " The scope changed after this research, so treat it as out of date." if s["research"]["stale"] else ""
        out += _section("🔎 Market reference, not requirements", [synthesis["summary"] + stale])
    elif s["research"]["route"] == "research":
        out += _section("🔎 Market reference", [s["research"]["reason"]])
    elif s["research"]["route"] == "skip":
        out += _section("🔎 Market reference", ["Market research was not part of this run. " + s["research"]["reason"]])
    for product in s["research"]["competitors"]:
        if product.get("access") == "blocked":
            out.append(f"- {product['name']} was not reviewed ({product.get('error', 'page unavailable')}).")
        elif product.get("vision_error"):
            out.append(
                f"- {product['name']} was reviewed from page text. Image analysis failed ({product['vision_error']})."
            )
    out += _section("Questions for the client", [f"{n}. {q['text']}" for n, q in enumerate(s["questions"], 1)])
    out += _section("Glossary", [f"- **{g['term']}**: {g['definition']}" for g in s["glossary"]])
    return "\n".join(out).strip() + "\n"


def _quote(text: str) -> list[str]:
    return ["> " + line for line in text.splitlines()] + [""]


def _research_export(s: State, screenshot_link: Callable[[str], str | None]) -> list[str]:
    research = s["research"]
    lines = [research["reason"]] if research.get("reason") else []
    if research.get("stale"):
        lines += ["The scope changed after this research. Treat the findings as out of date."]
    if discovery := research.get("discovery"):
        lines += [
            f"- Discovery: {discovery['status']}. {discovery['result_count']} results, "
            f"{discovery['candidate_count']} candidates.",
            *[f"- {error}" for error in discovery["errors"]],
        ]
    lines += [f"- Search query: {q}" for q in research["queries"]]
    for candidate in research["candidates"]:
        lines.append(f"- Candidate: {candidate['name']} — <{candidate['url']}>. {candidate.get('fit_reason', '')}")
    if (synthesis := research.get("synthesis")) and synthesis.get("matrix"):
        lines += ["", "### Feature comparison", ""]
        lines += [f"- {row['feature']}: {', '.join(row['products'])}" for row in synthesis["matrix"]]
    for c in research["competitors"]:
        lines += ["", f"### {c['name']}", "", f"- Selected address: <{c['url']}>"]
        if c.get("selection_source"):
            lines.append(f"- Selection source: {c['selection_source']}")
        if c.get("page_title"):
            lines.append(f"- Captured page title: {c['page_title']}")
        if c.get("discovery_title"):
            lines.append(f"- Title from search: {c['discovery_title']}")
        if c.get("final_url") and c["final_url"] != c["url"]:
            lines.append(f"- Page reached: <{c['final_url']}>")
        access = c.get("access")
        if access == "blocked":
            lines.append(f"- Not reviewed: {c.get('error', 'Page unavailable')}")
            continue
        if access not in ("ok", "sample"):
            lines.append("- Review has not completed.")
            continue
        basis = c.get("review_basis") or "review method unrecorded"
        lines.append(f"- {'Sample review' if access == 'sample' else 'Reviewed'}: {basis.replace('_', ' ')}.")
        if c.get("capture_error"):
            lines.append(f"- Visual evidence: {c['capture_error']}.")
        if c.get("vision_error"):
            lines.append(f"- Image analysis failed ({c['vision_error']}).")
        if c.get("capture_status") == "rendered" and c.get("palette"):
            lines.append(f"- Observed palette: {', '.join(c['palette'])}")
        if name := c.get("screenshot"):
            link = screenshot_link(name)
            if link:
                qualifier = "" if c.get("capture_status") == "rendered" else " (capture quality unverified)"
                lines.append(f"- [Captured image{qualifier}]({link})")
            else:
                lines.append("- The recorded screenshot file is unavailable.")
        for feature in c.get("features", []):
            record = c.get("feature_evidence", {}).get(feature)
            lines.append(f"- {'Sample' if access == 'sample' else 'Reported'} feature: {feature}")
            if record:
                lines += [f"  Source: <{record['url']}>", *_quote(record["quote"])]
        if c.get("flow"):
            lines.append(f"- Flow ({c.get('flow_basis', 'unrecorded')}): {' → '.join(c['flow'])}")
        lines += [f"- Reported complaint: {complaint}" for complaint in c.get("complaints", [])]
    return lines


def dashboard_brief_markdown(
    s: State,
    events: list[dict[str, Any]],
    screenshot_link: Callable[[str], str | None],
    *,
    run_status: str | None = None,
    run_error: str | None = None,
    run_performance: dict[str, Any] | None = None,
) -> str:
    """Keep the reviewed brief and append the evidence and history available at download time."""
    out = [s["brief"]["markdown"].rstrip(), "", "# Planning record", ""]
    docs = {d["id"]: d["name"] for d in s["source"]["documents"]}
    proof = []
    for r in s["requirements"]:
        evidence, approval = r.get("evidence", []), r.get("approval")
        if not (evidence or approval or r.get("grill_ref") or r.get("from_idea")):
            continue
        proof += [f"- **{r['id']}** {r['status'].replace('_', ' ')}"]
        if approval:
            proof += [f"  - Approval by {approval.get('by')} at {approval.get('at')}: {approval.get('response')}"]
        if gap := r.get("from_gap"):
            proof.append(f"  - Gap reference: {gap}")
        if ref := r.get("grill_ref"):
            proof.append(f"  - Grill reference: {ref}")
        if ref := r.get("from_idea"):
            proof.append(f"  - Idea reference: {ref}")
        for item in evidence:
            source = item["source_id"]
            proof += [f"  - Source: {docs.get(source, source)} ({source})", *_quote(item["quote"])]
    out += _section("Requirement evidence and approvals", proof)
    out += _section("Research evidence and coverage", _research_export(s, screenshot_link))

    summary = idea_summary(s)
    innovation = s["innovation"]
    ideas = [summary["message"]]
    for idea in innovation["ideas"]:
        status = idea["status"]
        if idea["bucket"] == "avoid" and status == "suggested":
            status = "reference recommendation"
        ideas += [
            "",
            f"- **{idea['id']} {idea['title']}** — {status} / {idea['bucket']} / {idea['release']}",
            f"  - {idea['description']}",
            f"  - Value {idea['value']}/5, effort {idea['effort']}/5, fit {idea['fit']}/5. {idea['reason']}",
            f"  - Basis: {idea['basis']} {idea.get('link', '')}. Requirement: {idea.get('requirement_id', '')}.",
        ]
        if idea.get("research_feature"):
            ideas.append(f"  - Observed feature: {idea['research_feature']}")
        if approval := idea.get("approval"):
            ideas.append(f"  - {approval.get('by')}, {approval.get('at')}: {approval.get('response')}")
    occupied = {i["bucket"] for i in innovation["ideas"]}
    ideas += [
        f"- {bucket.title()}: {note}" for bucket, note in summary["bucket_notes"].items() if bucket not in occupied
    ]
    out += _section("Idea evaluations and decisions", ideas)
    out += _section(
        "Design directions",
        [f"- **{d['name']}** ({d['mood']}): {', '.join(d['palette'])}" for d in innovation["design_directions"]],
    )
    if originality := innovation.get("originality_report"):
        limits = originality["limits"]
        scores = []
        if originality.get("compared_features") == 0:
            scores.append("- No verified competitor features were available for wording comparison.")
        else:
            scores += [
                f"- {r['idea']}: wording match {r['similarity']:.0%} (limit {limits['text_similarity_max']:.0%})."
                for r in originality["text"]
            ]
        if originality.get("compared_palettes") == 0:
            scores.append("- No captured competitor palettes were available for color comparison.")
        else:
            scores += [
                f"- {r['direction']}: color distance {r['delta_e']} (minimum {limits['palette_delta_e_min']})."
                for r in originality["palettes"]
            ]
        scores += [f"- Adoption share {originality['adopt_share']:.0%} (limit {limits['adopt_share_max']:.0%})."]
        scores += [f"- {p['reason']}" for p in originality["problems"]]
        out += _section("Originality checks", scores)

    grill = []
    for entry in s["grill"]["log"]:
        grill += [
            f"- **{entry['qid']}** {entry['question']}",
            f"  - System suggestion: {entry['recommended']}",
            f"  - PM action: {entry['action']}. Authority recorded: {'yes' if entry['has_authority'] else 'no'}.",
        ]
        if entry.get("answer"):
            grill += _quote(entry["answer"])
    out += _section("Grill history", grill)
    for rnd in s["client_rounds"]:
        answers = {a["question_id"]: a["answer"] for a in rnd["answers"]}
        items = []
        for q in rnd["questions"]:
            gap_ref = f" ({q['gap_id']})" if q.get("gap_id") else ""
            items += [f"- **{q['id']}**{gap_ref} {q['text']}"]
            if answers.get(q["id"], "").strip():
                items += _quote(answers[q["id"]])
            else:
                items += ["  - No answer submitted."]
        out += _section(f"Client interview round {rnd['round']} — {rnd['respondent']}", items)
    out += _section("Unresolved decisions", [f"- **{g['id']}** {g['ask'] or g['title']}" for g in open_gaps(s)])
    out += _section("Brief revisions", [f"- v{c['version']} — {c['at']}: {c['summary']}" for c in s["changelog"]])

    qa = s["qa"]
    handoff = [f"- Run status: {run_status}."] if run_status else []
    if run_error:
        handoff.append(f"- Recorded failure: {run_error}")
    if baseline := s.get("baseline"):
        status = "client-approved" if baseline["type"] == "client_approved" else "provisional"
        handoff.append(f"- Baseline v{baseline['version']} ({status}) approved by {baseline['approved_by']}.")
    if (s.get("prd") or {}).get("markdown"):
        handoff.append("- PRD generated from the approved baseline.")
    elif s.get("prd"):
        handoff.append("- PRD draft is incomplete.")
    if s["slices"]:
        if qa.get("handoff_override"):
            handoff.append("- Backlog approved with a handoff QA override.")
        elif not qa["handoff"] or any(not c["passed"] for c in qa["handoff"]):
            handoff.append("- Backlog drafted. Handoff checks are pending or have failed.")
        else:
            handoff.append("- Backlog generated and handoff checks passed.")
    else:
        handoff.append("- No backlog has been generated.")
    for issue in qa.get("issues", []):
        handoff.append(f"- Brief QA issue: {issue['message']}")
    for check in qa["handoff"]:
        handoff.append(f"- {'Passed' if check['passed'] else 'Failed'}: {check.get('label') or check.get('title')}")
    out += _section("Handoff readiness", handoff)
    if backlog_exportable(s):
        out += [slices_markdown(s).rstrip(), ""]
    out += _station_export(events, s["meta"].get("usage", {}), run_performance)
    return "\n".join(out).strip() + "\n"


def _station_export(
    events: list[dict[str, Any]], total: dict[str, Any], performance: dict[str, Any] | None = None
) -> list[str]:
    names = {st.id: st.name for st in get_registry().stations}
    stations: dict[int, list[dict[str, Any]]] = {n: [] for n in names}
    timeline = []
    gate_starts: dict[str, datetime] = {}
    failure_at: datetime | None = None
    gate_seconds = recovery_seconds = 0.0
    prd_started = 0
    for event in events:
        kind = event["type"]
        stamp = datetime.fromisoformat(event["ts"])
        if kind == "station.started":
            if failure_at is not None:
                recovery_seconds += (stamp - failure_at).total_seconds()
                failure_at = None
            if event["station"] == 22:
                prd_started = event["id"]
        elif kind == "station.failed" and not event.get("retrying"):
            failure_at = stamp
        elif kind == "gate.opened":
            gate_starts[event["gate"]] = stamp
        elif kind == "gate.resolved" and (start := gate_starts.pop(event["gate"], None)):
            gate_seconds += (stamp - start).total_seconds()
        if (station := event.get("station")) in names and kind.startswith("station."):
            stations[station].append(event)
            message = next((event.get(k) for k in ("summary", "message", "reason", "error") if event.get(k)), None)
            line = f"{names[station]} — {message or kind.removeprefix('station.')}"
        elif kind in ("gate.opened", "gate.resolved"):
            line = f"{event['gate']} — {event.get('action', 'opened')}"
            if event.get("by"):
                line += f" by {event['by']}"
        elif kind in ("loop.retry", "run.paused", "run.completed"):
            line = kind.replace(".", " ")
        else:
            continue
        timeline.append(f"- {event['ts']} {line}")
        if kind in ("station.completed", "station.failed") and event.get("attempt_id"):
            stage = f"{event['stage']}, " if event.get("stage") else ""
            timeline[-1] += f" ({stage}{event['duration_ms']:,} ms, {event['tokens']:,} reported tokens)"
        timeline.extend(f"  - {issue['message']}" for issue in event.get("issues", []))
    tokens = total.get("tokens")
    usage = [f"Recorded run usage: {tokens:,} tokens.", ""] if tokens is not None else []
    if performance:
        if (reported := performance["reported_tokens"]) is not None:
            usage.extend(
                [
                    f"Provider-reported run usage: {reported:,} tokens. "
                    f"Attempts without reported token counts: {performance['unmetered_attempts']}.",
                    "",
                ]
            )
        usage.extend(
            [
                f"Recorded processing: {performance['machine_seconds']:.3f} s. "
                f"Resolved gate waits: {gate_seconds:.3f} s. "
                f"Recorded failure-to-retry gaps: {recovery_seconds:.3f} s.",
                "",
            ]
        )
    usage += [
        "| Station | Latest event | Visits | Time (ms) | Tokens | Cost (USD) |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for n, history in stations.items():
        measured = [e for e in history if e["type"] in ("station.completed", "station.failed") and "duration_ms" in e]
        visits = sum(e["type"] == "station.started" for e in history)
        status = history[-1]["type"].removeprefix("station.") if history else "not started"
        if status in ("started", "progress"):
            status = "running"
        if status == "completed" and history[-1].get("passed") is False:
            status = "review rejected"
        if n == 19 and status == "failed" and not history[-1].get("attempt_id") and prd_started > history[-1]["id"]:
            status = "recovered (legacy telemetry)"
        elapsed = sum(e["duration_ms"] for e in measured)
        tokens = sum(e.get("tokens", 0) for e in measured)
        cost = sum(e.get("cost_usd") or 0 for e in measured)
        priced = bool(measured) and all(
            e.get("cost_usd") is not None and not e.get("cost_unavailable") for e in measured
        )
        cost_display = f"{cost:.6f}" if priced else "—"
        usage.append(
            f"| {n}. {names[n]} | {status} | {visits} | "
            f"{elapsed if measured else '—'} | {tokens if measured else '—'} | {cost_display} |"
        )
    return _section("Station telemetry", usage) + _section("Run history", timeline)


def packet_markdown(s: State) -> str:
    out = [f"# Questions about {s['meta']['title']}", "", for_client(s["brief"]["summary"]), ""]
    for n, q in enumerate(s["questions"], 1):
        out += [f"## {n}. {q['text']}", "", q["why"], ""]
        out += [f"- {o}" for o in q["options"]] + ([""] if q["options"] else [])
    return "\n".join(out).strip() + "\n"


def prd_markdown(s: State) -> str:
    p, base = s["prd"], s["baseline"]
    reqs = {r["id"]: r for r in s["requirements"]}
    lines = lambda items: [f"- {i}" for i in items]  # noqa: E731
    out = [f"# {s['meta']['title']}: product requirements", ""]
    kind = "Approved by the client" if base["type"] == "client_approved" else "Provisional, approved by the PM"
    out += [f"Baseline: brief v{base['version']}. {kind} ({base['approved_by']}).", ""]
    out += _section("Problem", [p["problem"]]) + _section("Goals", lines(p["goals"]))
    out += _section("Users", lines(p["users"]))
    if s.get("research", {}).get("reason"):
        out += _section("Research basis and limits", [s["research"]["reason"]])
    buildable = [i for i in base["requirement_ids"] if not is_non_buildable(reqs[i])]
    constraints = [i for i in base["requirement_ids"] if is_non_buildable(reqs[i])]
    out += _section(
        "Requirements",
        [f"- **{i}** [{reqs[i]['release']}] {reqs[i]['text']}" for i in buildable],
    )
    out += _section(
        "Constraints",
        [f"- **{i}** [{reqs[i]['release']}] {reqs[i]['text']}" for i in constraints],
    )
    out += _section("Assumptions to confirm", lines(base["assumptions"]))
    out += _section("Not included", lines(p["non_goals"])) + _section("How we measure success", lines(p["metrics"]))
    return "\n".join(out).strip() + "\n"


def slices_markdown(s: State) -> str:
    out = ["# Issues", ""]
    if s["qa"].get("handoff_override"):
        failed = [c.get("label") or c["title"] for c in s["qa"]["handoff"] if not c["passed"]]
        note = f" ({'; '.join(failed)})" if failed else ""
        out += [f"> Approved with check override{note}.", ""]
    for x in s["slices"]:
        out += [f"## {x['id']}: {x['title']}", "", x["goal"], ""]
        out += [f"- Delivers: {', '.join(x['traces'])}", f"- Layers: {', '.join(x['layers'])}"]
        out += [f"- Depends on: {', '.join(x['depends_on']) or 'nothing'}"]
        out += [f"- Who: {'needs a person' if x['mode'] == 'needs_human' else 'can run unattended'}", ""]
        out += ["Acceptance criteria:", "", *[f"- {a}" for a in x["acceptance"]], ""]
        if x["excludes"]:
            out += [f"Not included: {', '.join(x['excludes'])}", ""]
    return "\n".join(out).strip() + "\n"


def _cell(value: str) -> str:
    """Stop spreadsheet apps from running text as a formula."""
    return f"'{value}" if value[:1] in "=+-@\t\r" and value else value


def issues_csv(s: State) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "title", "goal", "layers", "traces", "depends_on", "acceptance", "excludes", "mode"])
    for x in s["slices"]:
        w.writerow(
            _cell(v)
            for v in (
                x["id"], x["title"], x["goal"], " ".join(x["layers"]), " ".join(x["traces"]),
                " ".join(x["depends_on"]), "\n".join(x["acceptance"]), "; ".join(x["excludes"]), x["mode"],
            )
        )  # fmt: skip
    return buf.getvalue()
