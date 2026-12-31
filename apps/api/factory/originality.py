"""Station 14: deterministic originality measurements."""

import re
from typing import Any

from coloraide import Color


def delta_e(a: str, b: str) -> float:
    return float(Color(a).delta_e(Color(b), method="2000"))


def palette_distance(ours: list[str], theirs: list[str]) -> float:
    """Mean distance from each of our colors to its closest match. 0 means the palette was copied."""
    if not ours or not theirs:
        return 100.0
    return sum(min(delta_e(a, b) for b in theirs) for a in ours) / len(ours)


def ngrams(text: str, n: int = 3) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", text.casefold())
    if len(words) < n:
        return {tuple(words)} if words else set()
    return {tuple(words[i : i + n]) for i in range(len(words) - n + 1)}


def similarity(a: str, b: str) -> float:
    x, y = ngrams(a), ngrams(b)
    return len(x & y) / len(x | y) if x and y else 0.0


def evaluate(
    innovation: dict[str, Any],
    competitors: list[dict[str, Any]],
    limits: dict[str, float],
    look_alikes: list[str],
) -> dict[str, Any]:
    active = [i for i in innovation["ideas"] if i["status"] == "suggested" and i["bucket"] != "avoid"]
    features = [(c["name"], f) for c in competitors for f in c.get("features", [])]
    observed_palettes = [c["palette"] for c in competitors if c.get("palette") and c.get("access") != "blocked"]
    problems: list[dict[str, str]] = []

    text = []
    for idea in active:
        score, source = max(((similarity(idea["description"], f), name) for name, f in features), default=(0.0, ""))
        text.append({"idea": idea["id"], "similarity": round(score, 3), "closest": source})
        if score > limits["text_similarity_max"]:
            problems.append({"idea": idea["id"], "reason": f"Wording is too close to {source}."})
        if idea.get("copied_from_competitor"):
            problems.append({"idea": idea["id"], "reason": "Marked as copied from a competitor."})
        if idea["id"] in look_alikes:
            problems.append({"idea": idea["id"], "reason": "Reviewer found it looks like a copy."})
        if idea["basis"] != "hypothesis" and not idea.get("link"):
            problems.append({"idea": idea["id"], "reason": "No need, pain point or analogy behind it."})

    palettes = []
    for d in innovation["design_directions"]:
        nearest = min((palette_distance(d["palette"], palette) for palette in observed_palettes), default=100.0)
        palettes.append({"direction": d["name"], "delta_e": round(nearest, 1)})
        if nearest < limits["palette_delta_e_min"]:
            problems.append({"direction": d["name"], "reason": "Colors are too close to a competitor."})

    share = sum(i["bucket"] == "adopt" for i in active) / len(active) if active else 0.0
    if share > limits["adopt_share_max"]:
        problems.append({"reason": "Too many ideas only adopt common features."})
    return {
        "passed": not problems,
        "problems": problems,
        "text": text,
        "palettes": palettes,
        "adopt_share": round(share, 2),
        "compared_features": len(features),
        "compared_palettes": len(observed_palettes),
        "limits": limits,
    }
