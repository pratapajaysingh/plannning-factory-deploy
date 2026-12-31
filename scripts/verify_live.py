"""Replay the supplied live cases with simulated reviewers in an isolated database.

Run from the repository root with apps/api/.venv/bin/python scripts/verify_live.py.
This uses paid providers. Never override QA or print raw provider responses.
"""

import argparse
import json
import logging
import os
import re
import sys
import tempfile
import time
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs/live_outputs/verification"
DEST = OUTPUT / datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")


def safe_json(data):
    text = json.dumps(data, ensure_ascii=False, indent=2)
    for k, v in os.environ.items():
        if v and k.endswith(("_KEY", "_SECRET", "_TOKEN", "_PASSWORD", "_CLIENT_ID")):
            text = text.replace(json.dumps(v, ensure_ascii=False)[1:-1], "[redacted]")
    text = re.sub(r'(?i)(authorization|cookie|x-api-key)\s*:\s*[^"\\]*', "[redacted]", text)
    return re.sub(r"(?i)(?:bearer\s+|nvapi-|tvly-|sk-)[\w.\-+/=]{6,}", "[redacted]", text)


def save(label, data):
    target = DEST / (label + ".json")
    temp = target.with_suffix(".tmp")
    temp.write_text(safe_json(data) + "\n", encoding="utf-8")
    temp.replace(target)


class Progress(logging.Handler):
    def __init__(self, label, request, stream):
        super().__init__()
        self.label = label
        self.stream = stream
        self.start = time.monotonic()
        self.result = {
            "request": request,
            "mode": "live",
            "status": "started",
            "questions": [],
            "usage": {"tokens": None, "cost_usd": None},
            "events": [],
        }
        self.unpriced = False
        self.record("request", request=request)

    def emit(self, record):
        self.record(thread=record.threadName, **record.progress)

    def record(self, event, **fields):
        with self.lock:
            elapsed = round(time.monotonic() - self.start, 2)
            entry = dict(event=event, elapsed_s=elapsed, **fields)
            self.result["events"].append(entry)
            self.result["elapsed_s"] = elapsed
            if event == "llm.response":
                usage = self.result["usage"]
                if fields["tokens"] is not None:
                    usage["tokens"] = (usage["tokens"] or 0) + fields["tokens"]
                self.unpriced |= fields["cost_usd"] is None
                if self.unpriced:
                    usage["cost_usd"] = None
                else:
                    usage["cost_usd"] = round((usage["cost_usd"] or 0) + fields["cost_usd"], 8)
            print(self.label, safe_json(entry).replace("\n", ""), file=self.stream, flush=True)
            save(self.label, self.result)


def run(c, progress):
    result = progress.result
    label, request = progress.label, result["request"]
    p = c.post(
        "/api/projects",
        json={
            "title": "Verification case " + label,
            "client_name": "Test client",
            "raw_text": request,
        },
    ).json()
    rid = c.post("/api/projects/" + p["id"] + "/runs", json={"llm_mode": "live", "research": "on"}).json()["id"]
    url = "/api/runs/" + rid
    for _ in range(75):
        heartbeat = time.monotonic() + 15
        deadline = time.monotonic() + 1800
        while True:
            r = c.get(url).json()
            if r["status"] in ("completed", "failed"):
                break
            if r["status"] == "waiting" and (g := c.get(url + "/gates").json()):
                break
            if time.monotonic() > deadline:
                raise TimeoutError
            if time.monotonic() >= heartbeat:
                progress.record("waiting", station=r.get("station"))
                heartbeat = time.monotonic() + 15
            time.sleep(0.25)
        s = c.get(url + "/state").json()
        if s and "meta" in s:
            result["ideas"] = [
                i["title"] for i in s["innovation"]["ideas"] if i["status"] == "suggested" and i["release"] != "Cut"
            ]
            result["qa_passed"] = s["qa"]["passed"]
            result.update(
                qa=s["qa"],
                research=s["research"],
                innovation=s["innovation"],
                baseline=s["baseline"],
                glossary=s["glossary"],
                requirements=s["requirements"],
                gaps=s["gaps"],
                grill=s["grill"]["log"],
                client_rounds=s["client_rounds"],
                client_questions=s["questions"],
                decisions=s["decisions"],
                idea_summary=result["ideas"] or ("No new ideas to suggest." if s["brief"]["markdown"] else "Pending"),
                queries=s["research"]["queries"],
                competitors=[a["name"] for a in s["research"]["competitors"]],
                brief=s["brief"]["markdown"],
                prd=(s["prd"] or {}).get("markdown"),
                slices=s["slices"],
            )
        result["status"] = r["status"]
        if r["status"] in ("failed", "completed"):
            if r["status"] == "failed":
                result["failure"] = {"station": r.get("station"), "reason": r.get("error")}
            elif not verified(result):
                result.update(status="incomplete", failure=verification_issues(result))
            break
        gate = g[0]["gate"]
        data = g[0]["payload"]
        progress.record("gate", gate=gate)
        body = {"action": "approve"}
        target = url + "/gates/" + gate
        if gate == "grill":
            q = data["question"]
            progress.record("question", text=q["text"], suggested=q["recommended"])
            result["questions"].append([q["qid"], q["text"], q["recommended"]])
            body = {
                "qid": q["qid"],
                "action": "answer",
                "answer": q["recommended"],
                "has_authority": True,
            }
            target = url + "/grill/answer"
        elif gate == "gate1":
            body.update(competitors=data["candidates"])
        elif gate == "originality":
            body.update(action="drop")
        elif gate == "client":
            target = "/api/projects/" + p["id"] + "/client-answers"
            answers = []
            for q in s["questions"]:
                rec = next(
                    (d["recommended"] for d in s["decisions"] if d["id"] == q["decision_id"]),
                    None,
                )
                progress.record("question", text=q["text"], suggested=rec)
                result["questions"].append([q["id"], q["text"], rec])
                answers.append(
                    {
                        "question_id": q["id"],
                        "answer": rec or (q["options"] or ["No additional decision"])[0],
                    }
                )
            body = {
                "round": data["round"],
                "respondent": "Simulated reviewer",
                "answers": answers,
                "idea_decisions": [],
            }
        elif gate == "gate3":
            body.update(action="client_approved", approver="Simulated reviewer")
        save(label, result)
        response = c.post(target, json=body)
        if response.status_code != 202:
            detail = response.json().get("detail") if response.status_code == 422 else None
            result["status"] = "blocked at " + gate
            result["failure"] = {
                "gate": gate,
                "status": response.status_code,
                "reason": detail if isinstance(detail, str) else "Gate rejected",
            }
            break
    else:
        result.update(status="incomplete", failure="Review limit reached")
    return result["status"]


def verification_issues(result):
    qa = result.get("qa", {})
    issues = []
    if not qa.get("passed") or qa.get("issues") or qa.get("brief_override") or qa.get("handoff_override"):
        issues.append("QA failed, has outstanding issues or was overridden")
    for group in ("checks", "handoff"):
        if not qa.get(group) or not all(c["passed"] for c in qa[group]):
            issues.append(f"Missing or failed QA group: {group}")
    for key in ("brief", "prd", "slices", "baseline", "queries"):
        if not result.get(key):
            issues.append(f"Missing {key}")
    research = result.get("research", {})
    if research.get("route") != "research":
        issues.append("Research did not run")
    if result.get("competitors") and not research.get("synthesis"):
        products = research.get("competitors", [])
        reasons = sorted({c["error"] for c in products if c.get("error")})
        issues.append(
            f"No synthesis for {len(result['competitors'])} selected products. "
            + (", ".join(reasons) or research.get("reason", ""))
        )
    return issues


def verified(result):
    return not verification_issues(result)


def main():
    cases = ("recipe", "gym", "attendance")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=cases, help="Replay one saved request instead of all three.")
    selected = parser.parse_args().case
    sys.path.insert(0, str(ROOT / "apps/api"))
    load_dotenv(ROOT / ".env")
    DEST.mkdir(parents=True)
    results = {}
    stream = sys.stdout
    print(DEST, flush=True)
    with (
        tempfile.TemporaryDirectory() as tmp,
        open(os.devnull, "w") as quiet,
        redirect_stdout(quiet),
        redirect_stderr(quiet),
    ):
        os.environ.update(
            LLM_MODE="live",
            DATABASE_URL="sqlite:///" + tmp + "/live.db",
            ARTIFACT_DIR=tmp + "/artifacts",
        )
        from factory.api import create_app

        with TestClient(create_app()) as client:
            from factory.diagnostics import logger

            logger.setLevel(logging.INFO)
            logger.propagate = False
            for label in (selected,) if selected else cases:
                fixture = OUTPUT / (label + ".json")
                request = json.loads(fixture.read_text(encoding="utf-8"))["request"]
                progress = Progress(label, request, stream)
                logger.addHandler(progress)
                try:
                    results[label] = run(client, progress)
                except Exception as exc:
                    results[label] = "failed"
                    progress.result.update(status="failed", failure=type(exc).__name__)
                finally:
                    logger.removeHandler(progress)
                    progress.record(
                        "finished",
                        status=results[label],
                        failure=progress.result.get("failure"),
                        usage=progress.result["usage"],
                        qa=progress.result.get("qa"),
                    )
    for name, status in results.items():
        print(name, status)
    return 0 if results and all(x == "completed" for x in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
