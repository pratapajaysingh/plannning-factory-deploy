"""Conservative equivalence of short English capability statements.

An unfamiliar formulation can still be cited literally. Never infer an alias
from a shared topic, word overlap or a synthesizer's grouping alone.
"""

import re

# Direction matters. Only fold terms within the same grammatical role.
_ACTIONS = {
    "export": "export download",
    "import": "import upload",
    "remove": "remove delete erase",
    "create": "create add",
    "edit": "edit modify update",
    "view": "view display show",
    "search": "search find",
    "share": "share",
    "approve": "approve",
    "reject": "reject",
    "cancel": "cancel",
    "publish": "publish",
    "send": "send",
    "archive": "archive",
}
_VERBS = {verb: key for key, verbs in _ACTIONS.items() for verb in verbs.split()}
_NOUNS = {"bill": "invoice", "notification": "alert", "notice": "alert"}
_UNCERTAIN = re.compile(
    r"\b(?:not|never|no|cannot|without|unsupported|unavailable|disabled|unable|planned|soon|"
    r"future|roadmap|denied|forbidden|prevent|except|instead|unlike|lack\w*|\w+n['’]t)\b|\?"
)


def affirmative(label: str, quote: str) -> bool:
    if not label:
        return False
    match = re.search(rf"(?<!\w){re.escape(label)}(?!\w)", quote)
    if not match:
        return False
    # Check the containing statement, not unrelated copy on the same captured line.
    prefix = re.split(r"[.!?;]", quote[: match.start()])[-1]
    suffix = re.split(r"[.!;]", quote[match.end() :])[0]
    return not _UNCERTAIN.search(prefix + label + suffix)


def context(label: str, quote: str) -> tuple[str, str]:
    """Preserve the surrounding actor, conditions and result of the cited operation.

    Compare the entire local context conservatively. Unrecognized restrictions
    must not vanish when two labels are paraphrases or even literal matches.
    """
    before, _, after = quote.partition(label)
    actor = re.sub(r"\b(?:can|may|are able to|is able to)\s*$", "", before).strip()
    if actor in ("you", "users", "user"):
        actor = ""
    return actor, after.strip().rstrip(".")


def _operation(text: str) -> tuple[str, tuple[str, ...]] | None:
    words = re.findall(r"\w+", text)
    if len(words) < 2:
        return None
    if words[0] in _VERBS:
        verb, objects = words[0], words[1:]
    elif words[-1] in _VERBS:
        verb, objects = words[-1], words[:-1]
    else:
        return None
    if any(word in _VERBS or word in ("and", "or") for word in objects):
        return None
    resource = tuple(
        _NOUNS.get(noun, noun)
        for word in objects
        if word not in ("the", "a", "an", "your")
        for noun in [word.removesuffix("s") if not word.endswith(("ss", "us")) else word]
    )
    return (_VERBS[verb], resource) if resource else None


def equivalent(feature: str, label: str) -> bool:
    if feature == label:
        return True
    operation = _operation(feature)
    return operation is not None and operation == _operation(label)


def proposes(feature: str, title: str, description: str) -> bool:
    """A proposal can extend an operation, but cannot substitute a different one."""
    operation = _operation(feature)
    for text in (title, description):
        if _UNCERTAIN.search(text):
            continue
        if affirmative(feature, text):
            return True
        statement = re.sub(r"^.*?\b(?:can|may|able to) ", "", text)
        base = re.split(r"\b(?:with|using|via|as|by|before|after|when|in|from|to)\b", statement)[0]
        if operation and _operation(base) == operation:
            return True
    return False


def conflict(feature: str, labels: list[str]) -> bool:
    """Even an independent decision cannot reverse an identified operation."""
    known = {_operation(text) for text in [feature, *labels]}
    known.discard(None)
    return len(known) > 1
