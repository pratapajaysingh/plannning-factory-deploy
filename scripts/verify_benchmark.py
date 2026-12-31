#!/usr/bin/env python3
"""Live diagnostic benchmark for planning-factory, based on scripts/verify_live.py.

Put in scripts/ and run from repository root with the API virtualenv.
Uses real providers by default; simulated reviews are NOT real client approval.
Never invokes retries, overrides, or modifies the planning pipeline.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import UTC, datetime
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "A": ("Complex business rules", "Build a warehouse management platform that handles inventory across multiple warehouses, supplier orders, damaged goods, stock transfers and automatic replenishment."),
    "B": ("Multiple roles and permissions", "Build a university platform where professors create assessments, students submit assignments, teaching assistants evaluate submissions and administrators manage academic policies."),
    "C": ("Highly ambiguous project idea", "Build an application that helps small businesses manage their daily operations."),
}
REVIEW = {
    "A": ["All requested warehouse workflows retained", "Stock conservation and concurrent transfers", "Damage/quarantine and returns", "Supplier order lifecycle and replenishment policy", "Failure cases and acceptance criteria"],
    "B": ["All four requested roles retained", "Permission matrix and resource-level authorization", "Assessment/submission/evaluation lifecycle", "Policy changes, audit and grade visibility", "Cross-role denial cases and acceptance criteria"],
    "C": ["Clarification of business type, users and daily operations", "Scope and priorities traceable to actual simulated answers", "No invented client commitments", "Explicit assumptions and exclusions", "Coherent MVP and acceptance criteria"],
}
SECRET_NAME = re.compile(r"(?:API.?KEY|SECRET|TOKEN|PASSWORD|PASSWD|CREDENTIAL|AUTHORIZATION|COOKIE|PRIVATE.?KEY|CLIENT.?ID)$", re.I)
RAW_NAME = re.compile(r"^(?:raw_provider_response|provider_response|raw_response|raw_completion|raw_llm_response|headers|request_headers|response_headers)$", re.I)
TOKEN_PATTERN = re.compile(r"(?i)(?:bearer\s+|nvapi-|tvly-|sk-)[\w.\-+/=]{6,}")
TERMINAL = {"completed", "failed", "blocked", "cancelled", "canceled"}


def redact(value):
    if isinstance(value, dict):
        return {str(k): ("[redacted]" if SECRET_NAME.search(str(k)) or RAW_NAME.match(str(k)) else redact(v))
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str):
        for k, v in os.environ.items():
            if v and len(v) >= 4 and SECRET_NAME.search(k):
                value = value.replace(v, "[redacted]")
        value = TOKEN_PATTERN.sub("[redacted]", value)
        return re.sub(r"(?i)(authorization|cookie|x-api-key)\s*:\s*[^\n]+", r"\1: [redacted]", value)
    return value


def dump(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(redact(value), ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    tmp.replace(path)


def read(path, fallback=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def revision():
    def git(*args):
        try:
            return subprocess.check_output(["git", "-C", str(ROOT), *args], stderr=subprocess.DEVNULL, text=True, timeout=5).strip()
        except (OSError, subprocess.SubprocessError):
            return None
    return {"commit": git("rev-parse", "HEAD"), "dirty": bool(s) if (s := git("status", "--porcelain")) is not None else None}


class Progress(logging.Handler):
    """Persist structured diagnostics only, without raw provider messages."""
    def __init__(self, directory, label, mode, stream):
        super().__init__()
        self.directory = directory
        self.label = label
        self.stream = stream
        self.start = time.monotonic()
        self.result = {
            "case": label, "scenario": CASES[label][0], "request": CASES[label][1],
            "mode": mode, "reviewer": "Simulated reviewer", "status": "started",
            "questions": [], "gates": [], "events": [],
            "usage": {"tokens": None, "cost_usd": None, "responses": 0, "unknown_token_responses": 0, "unknown_cost_responses": 0},
        }
        directory.mkdir(parents=True, exist_ok=True)
        self.record("request", request=self.result["request"])

    def emit(self, record):
        fields = getattr(record, "progress", None)
        if isinstance(fields, dict) and "event" in fields:
            self.record(**({"thread": record.threadName} | fields))
        elif record.levelno >= logging.WARNING:
            self.record("diagnostic.warning", level=record.levelname, logger=record.name,
                        exception=record.exc_info[0].__name__ if record.exc_info else None)

    def record(self, event, **fields):
        with self.lock:
            entry = redact({"event": event, "elapsed_s": round(time.monotonic() - self.start, 3), **fields})
            self.result["events"].append(entry)
            self.result["elapsed_s"] = entry["elapsed_s"]
            if event == "llm.response":
                u = self.result["usage"]
                u["responses"] += 1
                tokens, cost = fields.get("tokens"), fields.get("cost_usd")
                if isinstance(tokens, (int, float)) and tokens >= 0:
                    u["tokens"] = (u["tokens"] or 0) + tokens
                else:
                    u["unknown_token_responses"] += 1
                if not isinstance(cost, (int, float)) or cost < 0:
                    u["unknown_cost_responses"] += 1
                    u["cost_usd"] = None
                elif not u["unknown_cost_responses"]:
                    u["cost_usd"] = round((u["cost_usd"] or 0) + cost, 8)
            line = self.label + " " + json.dumps(entry, ensure_ascii=False, default=str)
            print(line, file=self.stream, flush=True)
            with (self.directory / "events.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
            with (self.directory / "benchmark.log").open("a", encoding="utf-8") as f:
                f.write(line + "\n")
            self.save()

    def save(self):
        with self.lock:
            dump(self.directory / "result.json", self.result)


class ApiError(Exception):
    def __init__(self, method, path, status, detail=None):
        super().__init__(f"{method} {path}: HTTP {status}")
        self.info = {"method": method, "path": path, "http_status": status, "detail": detail}


def http(client, progress, method, path, *, body=None, expected=None):
    response = client.request(method, path, **({"json": body} if body is not None else {}))
    try:
        data = response.json()
    except ValueError:
        data = None
    ok = response.status_code == expected if expected is not None else 200 <= response.status_code < 300
    if method != "GET" or not ok:
        progress.record("http", method=method, path=path, status=response.status_code)
    if not ok:
        detail = data.get("detail") if isinstance(data, dict) else None
        # Keep validation locations/types/messages, never echo input or full body.
        if isinstance(detail, list):
            detail = [{k: e[k] for k in ("loc", "type", "msg") if k in e} for e in detail if isinstance(e, dict)]
        elif not isinstance(detail, str):
            detail = None
        raise ApiError(method, path, response.status_code, redact(detail))
    if data is None and method == "GET":
        raise ValueError(f"Expected JSON: {path}")
    return data


def snapshot(client, progress, url):
    state = http(client, progress, "GET", url + "/state")
    if not isinstance(state, dict) or "meta" not in state:
        return None
    dump(progress.directory / "final_state.json", state)
    for name in ("brief", "prd"):
        obj = state.get(name)
        if isinstance(obj, dict) and isinstance(obj.get("markdown"), str) and obj["markdown"]:
            path = progress.directory / "artifacts" / (name + ".md")
            path.parent.mkdir(exist_ok=True)
            path.write_text(redact(obj["markdown"]), encoding="utf-8")
    for name in ("requirements", "gaps", "decisions", "research", "innovation", "baseline", "glossary", "slices", "qa", "grill", "client_rounds", "questions"):
        if name in state:
            dump(progress.directory / "artifacts" / (name + ".json"), state[name])
    return state


def verification(state):
    issues, warnings = [], []
    if not isinstance(state, dict):
        return ["Missing final state"], warnings
    qa = state.get("qa") or {}
    if not qa.get("passed") or qa.get("issues") or qa.get("brief_override") or qa.get("handoff_override"):
        issues.append("QA not passed, outstanding issues, or override detected")
    for group in ("checks", "handoff"):
        checks = qa.get(group)
        if not isinstance(checks, list) or not checks or not all(isinstance(c, dict) and c.get("passed") is True for c in checks):
            issues.append("Missing or failed QA group: " + group)
    for key in ("brief", "prd"):
        if not (state.get(key) or {}).get("markdown"):
            issues.append("Missing " + key)
    for key in ("slices", "baseline"):
        if not state.get(key):
            issues.append("Missing " + key)
    research = state.get("research") or {}
    route = research.get("route")
    if route == "research":
        if not research.get("queries"):
            warnings.append("Research route has no recorded queries; inspect routing and evidence")
        if research.get("competitors") and not research.get("synthesis"):
            warnings.append("Selected competitors but no synthesis; inspect research errors")
        if not research.get("competitors"):
            warnings.append("No competitors recorded; verify search outcome")
    elif route == "skip":
        warnings.append("Research skipped: " + str(research.get("reason") or "reason missing"))
    else:
        warnings.append("Unknown or missing research route: " + str(route))
    if research.get("stale"):
        warnings.append("Research marked stale")
    return issues, warnings


class ReviewRequired(ValueError):
    pass


def gate_body(gate, data, state, progress, project_id, url):
    result = progress.result
    target = url + "/gates/" + gate
    body = {"action": "approve"}
    if gate == "grill":
        q = data["question"]
        answer = q.get("recommended")
        result["questions"].append({"gate": gate, "id": q["qid"], "text": q["text"], "recommended": answer, "answer": answer})
        if answer is None or answer == "":
            raise ReviewRequired("Grill question has no recommendation; review required")
        body = {"qid": q["qid"], "action": "answer", "answer": answer, "has_authority": True}
        target = url + "/grill/answer"
    elif gate == "gate1":
        body["competitors"] = data["candidates"]
    elif gate == "originality":
        body = {"action": "drop"}
    elif gate == "client":
        target = "/api/projects/" + project_id + "/client-answers"
        answers = []
        for q in state["questions"]:
            recommendation = next((d.get("recommended") for d in state["decisions"] if d["id"] == q["decision_id"]), None)
            options = q.get("options") or []
            answer = recommendation or (options[0] if options else None)
            result["questions"].append({"gate": gate, "id": q["id"], "text": q["text"], "recommended": recommendation, "options": options, "answer": answer})
            if answer is None or answer == "":
                raise ReviewRequired("Client question has no recommendation or option; review required")
            answers.append({"question_id": q["id"], "answer": answer})
        body = {"round": data["round"], "respondent": "Simulated reviewer", "answers": answers, "idea_decisions": []}
    elif gate == "gate3":
        body = {"action": "client_approved", "approver": "Simulated reviewer"}
    elif not re.fullmatch(r"gate\d+", gate):
        raise ReviewRequired("Unsupported gate: " + gate + "; manual review required")
    return target, body


def run(client, progress, timeout):
    result = progress.result
    deadline = time.monotonic() + timeout
    state = None
    url = None
    try:
        project = http(client, progress, "POST", "/api/projects", body={
            "title": "Benchmark case " + progress.label, "client_name": "Test client", "raw_text": result["request"]})
        result["project_id"] = project["id"]
        run_data = http(client, progress, "POST", "/api/projects/" + project["id"] + "/runs",
                        body={"llm_mode": result["mode"], "research": "on"})
        result["run_id"] = run_data["id"]
        url = "/api/runs/" + run_data["id"]
        progress.record("run.started", project_id=project["id"], run_id=run_data["id"])
        heartbeat = 0
        last = None
        last_gate = None
        last_post = 0
        while time.monotonic() < deadline:
            r = http(client, progress, "GET", url)
            status, station = r["status"], r.get("station")
            result["pipeline_status"], result["station"] = status, station
            now = time.monotonic()
            if (status, station) != last or now >= heartbeat:
                dump(progress.directory / "run.json", r)
                progress.record("run.status", status=status, station=station)
                try:
                    state = snapshot(client, progress, url) or state
                except Exception as exc:
                    progress.record("snapshot.error", kind=type(exc).__name__)
                heartbeat = now + 15
                last = (status, station)
            if status in TERMINAL:
                result["status"] = status
                if status != "completed":
                    result["failure"] = {"station": station, "reason": r.get("error"), "status": status}
                else:
                    issues, warnings = verification(state)
                    result["verification_issues"] = issues
                    result["research_warnings"] = warnings
                    if issues:
                        result["status"] = "incomplete"
                return
            if status == "waiting":
                gates = http(client, progress, "GET", url + "/gates")
                if gates:
                    g = gates[0]
                    gate, data = g["gate"], g["payload"]
                    fingerprint = json.dumps(redact(g), sort_keys=True, default=str)
                    if fingerprint == last_gate:
                        # An accepted review may be queued. Do not double-submit it
                        # or call it a failure merely because processing is slow.
                        if now - last_post >= 15:
                            progress.record("gate.still_waiting", gate=gate)
                            last_post = now
                        time.sleep(0.25)
                        continue
                    result["active_gate"] = gate
                    state = snapshot(client, progress, url) or state
                    dump(progress.directory / "pending_gate.json", g)
                    progress.record("gate", gate=gate)
                    target, body = gate_body(gate, data, state or {}, progress, project["id"], url)
                    result["gates"].append({"gate": gate, "payload": data, "simulated_submission": body})
                    progress.record("review.submit", gate=gate, body=body)
                    http(client, progress, "POST", target, body=body, expected=202)
                    last_gate, last_post = fingerprint, time.monotonic()
                    result.pop("active_gate", None)
                    (progress.directory / "pending_gate.json").unlink(missing_ok=True)
            else:
                last_gate = None
            time.sleep(0.25)
        result.update(status="timeout", failure={"station": result.get("station"), "reason": "Case deadline exceeded"})
    except ApiError as exc:
        result.update(status="blocked" if result.get("active_gate") else "failed", failure=exc.info | {"gate": result.get("active_gate"), "station": result.get("station")})
    except Exception as exc:
        result.update(status="blocked" if result.get("active_gate") else "failed",
                      failure={"kind": type(exc).__name__, "gate": result.get("active_gate"), "station": result.get("station"),
                               "frames": [{"file": f.filename, "line": f.lineno, "function": f.name} for f in traceback.extract_tb(exc.__traceback__)],
                               "reason": str(exc) if isinstance(exc, (KeyError, ModuleNotFoundError, ReviewRequired)) else None})
    finally:
        if url:
            try:
                snapshot(client, progress, url)
            except Exception as exc:
                progress.record("snapshot.error", kind=type(exc).__name__)
        progress.save()


def metrics(result):
    events = result.get("events", [])
    usage = result.get("usage", {})
    stations = [{k: e.get(k) for k in ("station", "agent", "duration_ms", "tokens", "cost_usd", "cost_unavailable", "elapsed_s", "summary")}
                for e in events if e.get("event") == "station.completed"]
    counts = Counter(e.get("event") for e in events)
    elapsed, tokens = result.get("elapsed_s"), usage.get("tokens")
    return {"elapsed_s": elapsed, "usage": usage, "station_completions": stations,
            "event_counts": dict(counts), "question_count": len(result.get("questions", [])),
            "gate_count": len(result.get("gates", [])),
            "runtime_at_most_5min": elapsed <= 300 if elapsed is not None and result.get("status") == "completed" else None,
            "tokens_at_most_40k": tokens <= 40000 if tokens is not None and not usage.get("unknown_token_responses") and result.get("status") == "completed" and usage.get("responses") else None,
            "target_note": "3–5 min, 20–40k tokens targets are observational, not QA gates. Usage sums reported LLM responses only."}


def worker(label, directory, mode, timeout):
    from contextlib import redirect_stdout, redirect_stderr
    stream = sys.stdout
    progress = Progress(directory, label, mode, stream)
    try:
        from dotenv import load_dotenv
        from fastapi.testclient import TestClient
        load_dotenv(ROOT / ".env")
        sys.path.insert(0, str(ROOT / "apps/api"))
        with tempfile.TemporaryDirectory(prefix="factory-benchmark-") as tmp, open(os.devnull, "w") as quiet:
            os.environ.update(LLM_MODE=mode, DATABASE_URL="sqlite:///" + tmp + "/live.db", ARTIFACT_DIR=tmp + "/artifacts")
            with redirect_stdout(quiet), redirect_stderr(quiet):
                from factory.api import create_app
                from factory.diagnostics import logger
                logger.setLevel(logging.INFO)
                logger.propagate = False
                with TestClient(create_app()) as client:
                    logger.addHandler(progress)
                    try:
                        run(client, progress, timeout)
                    finally:
                        logger.removeHandler(progress)
    except Exception as exc:
        progress.result.update(status="failed", failure={"kind": type(exc).__name__, "phase": "worker startup or shutdown",
                               "reason": str(exc) if isinstance(exc, (ModuleNotFoundError, ImportError)) else None,
                               "frames": [{"file": f.filename, "line": f.lineno, "function": f.name} for f in traceback.extract_tb(exc.__traceback__)]})
    finally:
        progress.record("finished", status=progress.result["status"], failure=progress.result.get("failure"), usage=progress.result["usage"])
        dump(directory / "metrics.json", metrics(progress.result))
    return 0 if progress.result["status"] == "completed" else 1


def write_summary(dest, selected, manifest):
    rows = {}
    for label in selected:
        d = dest / ("test_" + label)
        r = read(d / "result.json", {}) or {}
        m = metrics(r)
        rows[label] = {"scenario": CASES[label][0], "status": r.get("status", "not_started"),
                       "pipeline_status": r.get("pipeline_status"), "station": r.get("station"),
                       "run_id": r.get("run_id"), "failure": r.get("failure"),
                       "verification_issues": r.get("verification_issues", []), "research_warnings": r.get("research_warnings", []),
                       **{k: m[k] for k in ("elapsed_s", "usage", "question_count", "gate_count", "runtime_at_most_5min", "tokens_at_most_40k")}}
        if r:
            dump(d / "metrics.json", m)
    dump(dest / "summary.json", {"manifest": manifest, "cases": rows})
    lines = ["# Planning factory diagnostic benchmark", "", "Simulated reviewers; no real client approval. Semantic plan quality is pending manual review.", "",
             "| Case | Status | Seconds | Reported tokens | Questions |", "|---|---|---:|---:|---:|"]
    for k,r in rows.items():
        lines.append(f"| {k} | {r['status']} | {r['elapsed_s']} | {r['usage'].get('tokens')} | {r['question_count']} |")
    for k,r in rows.items():
        lines += ["", f"## {k}: {r['scenario']}", "", "Failure: " + json.dumps(r["failure"], ensure_ascii=False),
                  "QA verification issues: " + json.dumps(r["verification_issues"], ensure_ascii=False),
                  "Research warnings: " + json.dumps(r["research_warnings"], ensure_ascii=False), "", "Manual review (not asserted by keyword checks):"]
        lines += ["- [ ] " + item for item in REVIEW[k]]
    (dest / "report.md").write_text(redact("\n".join(lines)) + "\n", encoding="utf-8")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES.keys(), help="Run just one case")
    parser.add_argument("--mode", choices=("live", "mock"), default="live")
    parser.add_argument("--timeout", type=int, default=3600, help="Seconds per case, default 3600; not a question cap")
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.timeout < 1:
        parser.error("--timeout must be positive")
    if args.worker:
        if not args.case:
            parser.error("worker requires --case")
        return worker(args.case, args.worker, args.mode, args.timeout)
    if not (ROOT / "apps/api/factory/api.py").is_file():
        parser.error("Place this file in the repository's scripts/ directory first")
    dest = ROOT / "docs/live_outputs/benchmark" / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    dest.mkdir(parents=True)
    selected = [args.case] if args.case else list(CASES)
    manifest = {"revision": revision(), "mode": args.mode, "timeout_s_per_case": args.timeout,
                "cases": {k: CASES[k][1] for k in selected}, "review_policy": "Simulated recommendations; first client option only if recommendation missing; originality drop; regular approval endpoints only.",
                "created_at_utc": datetime.now(UTC).isoformat()}
    dump(dest / "manifest.json", manifest)
    print(f"Output: {dest}", flush=True)
    if args.mode == "live":
        print("LIVE benchmark: consumes provider API quota.", flush=True)
    interrupted = False
    for label in selected:
        directory = dest / ("test_" + label)
        directory.mkdir()
        cmd = [sys.executable, "-u", str(Path(__file__).resolve()), "--worker", str(directory),
               "--case", label, "--mode", args.mode, "--timeout", str(args.timeout)]
        try:
            completed = subprocess.run(cmd, cwd=ROOT, timeout=args.timeout + 90)
            if completed.returncode not in (0, 1) or not (directory / "result.json").exists():
                r = read(directory / "result.json", {}) or {}
                r.update(status="failed", failure={"kind": "WorkerExit", "return_code": completed.returncode})
                dump(directory / "result.json", r)
        except (subprocess.TimeoutExpired, KeyboardInterrupt) as exc:
            r = read(directory / "result.json", {}) or {}
            r.update(status="interrupted" if isinstance(exc, KeyboardInterrupt) else "timeout",
                     failure={"kind": type(exc).__name__, "reason": "Worker stopped; partial diagnostics retained"})
            dump(directory / "result.json", r)
            interrupted = isinstance(exc, KeyboardInterrupt)
        rows = write_summary(dest, selected, manifest)
        print(f"Case {label}: {rows[label]['status']}", flush=True)
        if interrupted:
            break
    rows = write_summary(dest, selected, manifest)
    bundle = shutil.make_archive(str(dest), "zip", root_dir=dest)
    print(f"Upload this ZIP for diagnosis: {bundle}", flush=True)
    return 130 if interrupted else (0 if all(r["status"] == "completed" for r in rows.values()) else 1)


if __name__ == "__main__":
    sys.exit(main())
