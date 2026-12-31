"""The shared state that travels through the workflow."""

from typing import Any

State = dict[str, Any]


def new_state(
    title: str, client_name: str, documents: list[dict[str, str]], options: dict[str, Any], mode: str
) -> State:
    from .llm import manifest
    from .settings import get_settings

    return {
        "meta": {
            "state_version": 3, "manifest": manifest(),
            "efficient": mode == "live" and get_settings().efficient_planning,
            "title": title, "client_name": client_name, "language": "en", "project_type": "generic",
            "category": "", "confidence": 0.0, "options": options, "llm_mode": mode, "sample": False,
            "usage": {"tokens": 0, "cost_usd": 0.0}, "pct": 0,
        },
        "source": {"documents": documents, "map": []},
        "requirements": [], "glossary": [], "gaps": [], "conflicts": [],
        "grill": {"log": [], "current": None, "stopped": False, "started": False, "warned": False},
        "research": {
            "route": None, "reason": "", "queries": [], "removed": 0, "candidates": [], "competitors": [],
            "synthesis": None, "stale": False, "batch": 0,
        },
        "innovation": {
            "needs": [], "pain_points": [], "ideas": [], "hero_idea": None, "design_directions": [],
            "originality_report": None, "feedback": [],
        },
        "decisions": [], "questions": [],
        "brief": {"version": 0, "markdown": "", "summary": "", "goal": "", "index": {}},
        "qa": {
            "retries": {"originality": 0, "qa": 0, "handoff": 0}, "issues": [], "checks": [], "handoff": [],
            "handoff_comment": "", "passed": None, "feedback": {}, "next": None,
        },
        "client_rounds": [], "pending_answers": None, "scope_changed": False, "baseline": None,
        "prd": None, "slices": [], "changelog": [], "score": None, "crates": {},
    }  # fmt: skip
