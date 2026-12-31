"""Game layer. Everything here is derived from the shared state."""

from typing import Any

from . import rules

State = dict[str, Any]

PHASES = {
    1: ("Understand", [1, 2]),
    2: ("Gaps and PM grill", [3, 4, 5]),
    3: ("Market research", [7, 8, 9, 10]),
    4: ("Innovation", [11, 12, 13, 14]),
    5: ("Synthesis and checks", [15, 16, 17, 18, 19]),
    6: ("Client answers", [20, 21]),
    7: ("Development handoff", [22, 23, 24]),
}

QUESTS: dict[int, tuple[str, str]] = {
    1: ("Read the request", "Extract the requirements"),
    2: ("Understand the request", "Find the gaps"),
    3: ("Find the gaps", "Grill the PM"),
    4: ("Grill the PM", "Fold in the answers"),
    5: ("Fold in the answers", "Choose a route"),
    6: ("Choose a route", "Research or write the brief"),
    7: ("Clean the search queries", "Scout the market"),
    8: ("Scout the market", "Approve the competitors"),
    9: ("Explore the competitors", "Combine the findings"),
    10: ("Combine the findings", "Find the real needs"),
    11: ("Find the real needs", "Invent something new"),
    12: ("Invent something new", "Score the ideas"),
    13: ("Score the ideas", "Prove they are original"),
    14: ("Prove they are original", "Merge the open points"),
    15: ("Merge the open points", "Choose the questions"),
    16: ("Choose the questions", "Write the brief"),
    17: ("Write the brief", "Run the checks"),
    18: ("Run the checks", "Verify the brief"),
    19: ("Verify the brief", "Review the draft brief"),
    20: ("Fold in client answers", "Save a new version"),
    21: ("Save a new version", "Approve the baseline"),
    22: ("Write the PRD", "Slice the PRD"),
    23: ("Slice the PRD", "Check the handoff"),
    24: ("Check the handoff", "Finish the project"),
}

GATE_QUESTS: dict[str, tuple[str, str]] = {
    "grill": ("Grill the PM", "Answer the question"),
    "gate1": ("Approve the competitors", "Explore the competitors"),
    "originality": ("Settle the copied ideas", "Merge the open points"),
    "gate2": ("Review the draft brief", "Send the questions"),
    "client": ("Wait for the client", "Fold in client answers"),
    "gate3": ("Approve the baseline", "Write the PRD"),
    "gate4": ("Approve the backlog", "Finish the project"),
}

# Which crates each station pulls in when it starts work.
PULLS: dict[int, set[str]] = {
    3: {"req"}, 4: {"gap"}, 5: {"req", "gap"}, 6: {"req", "gap"},
    10: {"evidence"}, 11: {"evidence"}, 13: {"idea"}, 14: {"idea"},
    15: {"req", "gap", "idea"}, 16: {"gap"}, 17: {"req", "gap", "idea"}, 18: {"req", "gap", "idea"},
    19: {"req", "gap", "idea"}, 20: {"req", "gap", "idea"}, 21: {"req", "gap", "idea"},
    22: {"approved"}, 23: {"approved"}, 24: {"approved"},
}  # fmt: skip
SHELF = 0  # the "reference only" shelf beside Gate 3


def crates_for(state: State) -> dict[str, dict[str, str]]:
    """One crate per tracked item. A requirement that settles a gap or idea takes over its crate."""
    crates: dict[str, dict[str, str]] = {}
    by_id = {r["id"]: r for r in state["requirements"]}
    for g in state["gaps"]:
        settled = by_id.get(g.get("resolved_by") or "")
        crates[g["id"]] = {
            "status": settled["status"] if settled else g["kind"],
            "label": g["title"],
            "kind": "gap",
        }
    for n, c in enumerate(state["research"]["competitors"], 1):
        crates[f"E{n}"] = {"status": "market_evidence", "label": c["name"], "kind": "evidence"}
    for i in state["innovation"]["ideas"]:
        if i["status"] != "blocked":
            crates[i["id"]] = {"status": "suggested", "label": i["title"], "kind": "idea"}
    for r in state["requirements"]:
        cid = r.get("from_gap") or r.get("from_idea") or r["id"]
        crates[cid] = {"status": r["status"], "label": r["text"], "kind": "req"}
    return crates


def progress(state: State, station: int, finished: bool = False) -> tuple[int, int]:
    """(phase, percent). Skipped optional phases are left out of the total."""
    researching = state["research"]["route"] == "research"
    active = [1, 2, 5, 6, 7]
    if researching:
        active.append(3)
        if state["meta"]["options"]["innovation"]:
            active.append(4)
    active.sort()
    if finished:
        return 7, 100
    phase = next((p for p, (_, ids) in PHASES.items() if station in ids), 2)
    ids = PHASES[phase][1]
    done = sum(p < phase for p in active)
    within = (ids.index(station) + 1) / len(ids) if station in ids else 1.0
    return phase, round(100 * (done + within) / len(active))


STARS = {
    "grounded": "Every confirmed item has proof",
    "no_blockers": "No blocking gaps at baseline",
    "qa": "The brief passed review",
    "original": "Ideas are original, or research was skipped openly",
    "handoff": "Every requirement is covered by end-to-end issues",
}


def score(state: State) -> dict[str, Any]:
    checks = state["qa"]["checks"]
    handoff = state["qa"]["handoff"]
    route = state["research"]["route"]
    report = state["innovation"]["originality_report"]
    has_ideas = state["meta"]["options"]["innovation"]
    original = (
        route == "skip" or (route == "research" and not has_ideas and bool(checks)) or bool(report and report["passed"])
    )
    vertical = {c["id"]: c["passed"] for c in handoff}
    earned = {
        "grounded": bool(checks) and not rules.ungrounded(state) and not rules.unlinked_internal(state),
        "no_blockers": bool(state["baseline"]) and not state["baseline"]["open_blockers"],
        "qa": bool(state["qa"]["passed"]),
        "original": original,
        "handoff": bool(handoff) and vertical["vertical"] and vertical["coverage"] and vertical["dag"],
    }
    return {
        "stars": sum(earned.values()),
        "breakdown": [{"key": k, "label": label, "earned": earned[k]} for k, label in STARS.items()],
    }
