"""Recognize explicit temporal examples in English Given/When/Then scenarios."""

import re
from datetime import datetime
from typing import Any

_ISO = r"\d{4}-\d\d-\d\d(?:(?:[t ]| at )\d\d:\d\d(?::\d\d(?:\.\d+)?)?(?:z| utc|[+-]\d\d:\d\d)?)?"
_CLOCK = re.compile(
    rf"\b(?:clock|now|today|current time)\b\s*(?:(?:is|fixed|frozen|set|at|to|on)\s+|[:=]\s*)*['\"]?({_ISO})\b"
)
_INTERVAL = r"(?:\d+|one|two|a|an) (?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)"
_FUTURE = rf"tomorrow|in the future|next (?:week|month|year)|in {_INTERVAL}|{_INTERVAL} from now"
_PAST = rf"yesterday|in the past|last (?:week|month|year)|{_INTERVAL} ago"
_EVENT = re.compile(
    r"\b(?P<role>valid (?:until|through|to)|expir(?:y|ation|e[sd]?|ing)|starts?|ends?|deadline|due|"
    r"scheduled for|dated|upcoming|future|until|start time|end time)"
    r"\b\s*(?:(?:date|time|of|is|at|on|was|for|set|to|exactly)\s+|[:=]\s*)*['\"]?"
    rf"(?:(?P<future>{_FUTURE})|(?P<past>{_PAST})|(?P<equal>now)|(?P<absolute>{_ISO}))\b"
)
_EXPIRED = re.compile(r"\b(?:expired|already (?:started|ended)|overdue|past (?:its |the )?(?:expiry|deadline))\b")
_DENY = re.compile(
    r"\b(?:den(?:y|ies|ied)|refus(?:e[sd]?|al)|reject\w*|block\w*|forbid\w*|cannot|"
    r"(?:not|never) (?:be )?(?:allow|grant|permit|accept)\w*|403|401)\b"
)
_GRANT = re.compile(
    r"\b(?:allow|grant|permit|accept|admit|authori[sz]\w*|approv\w*|succeed|success|can enter|may enter|"
    r"creat\w*|register\w*|cancel\w*|withdraw\w*|remov\w*)\b"
)


_VALIDITY = re.compile(r"\b(?:expir\w*|valid (?:until|through|to)|deadline)\b")
_DEADLINE_POLICY = re.compile(
    r"\b(?:(?:prevent|block|reject|deny)\w*[^.;]{0,60}\bregistrations?[^.;]{0,30}\bafter "
    r"(?:(?:the )?(?:published )?|its )deadline|cancel\w* (?:\w+ ){0,4}before (?:the |its )?deadline)\b"
)
_EXPLICIT_EXPIRY = re.compile(r"\b(?:expir\w*|valid (?:until|through|to))\b")
_BOUNDARY = re.compile(r"\b(?:at (?:or after )?|on |exactly (?:at )?)(?:the |its )?expir(?:y|ation)\b")
_AFTER = re.compile(r"\b(?:expired|(?:after|past) (?:the |its )?expir(?:y|ation))\b")
_BEFORE = re.compile(r"\b(?:valid|unexpired|before|until|prior to)\b")
_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
_COUNT = rf"(?:\d+|{'|'.join(_NUMBERS)})"
_OVERDUE_RULE = re.compile(rf"\boverdue\b[^.;]{{0,50}}?\b({_COUNT}) (?:calendar )?days? after (?:its |the )?due date\b")
_DUE_DATE = re.compile(
    rf"\bdue(?: date)? (?:is |of |on |at )?(?P<due>{_ISO}|today|yesterday|tomorrow|{_COUNT} days? ago)\b"
)
_STATUS_ACTION = re.compile(r"\b(?:view|list|check|inspect|review|evaluate|classify|refresh|display)\w*\b")
_OVERDUE_RESULT = re.compile(
    r"\b(?:(?P<negative>does not |do not |is not |are not |not )?"
    r"(?:appear\w* (?:in|on) (?:the )?overdue|(?:listed|shown|displayed) (?:in (?:the )?|as )overdue|"
    r"marked (?:as )?overdue|flagged (?:as )?overdue)"
    r"|(?:is|are|becomes?|stays?) (?P<status_negative>not )?overdue(?! (?:list|view|report)\b))\b"
)


def _number(word: str) -> int:
    return int(word) if word.isdigit() else _NUMBERS[word]


def overdue_days(text: str) -> int | None:
    match = _OVERDUE_RULE.search(text)
    return _number(match[1]) if match else None


def _required_examples(text: str) -> set[str]:
    needed: set[str] = set()
    deadline_policy = _DEADLINE_POLICY.search(text)
    if deadline_policy:
        needed.add("future" if "before" in deadline_policy[0] else "past")
    elif not _VALIDITY.search(text):
        return needed
    for clause in re.split(r"[.;]|\band\b", text):
        if _DENY.search(clause):
            if _BOUNDARY.search(clause):
                needed.add("equal")
            if _AFTER.search(clause):
                needed.add("past")
        elif _BOUNDARY.search(clause) and _GRANT.search(clause):
            needed.add("inclusive")
        elif _BEFORE.search(clause):
            needed.add("future")
    return needed


_SCHEDULE = re.compile(rf"""\b(?P<date>{_ISO})\b(?=['"]?,? (?:and )?time ['"]?\d{{1,2}}:\d{{2}})""")
_RELEVANT_SCHEDULE = re.compile(
    rf"\b(?:start(?:s|ed)?|end(?:s|ed)?|scheduled for)\b[^.;]{{0,50}}{_ISO}|"
    rf"\b(?:event|slot|appointment|meeting|session)\b[^.;]{{0,40}}\bon\s+{_ISO}[^.;]{{0,25}}\bat\s+\d{{1,2}}:\d{{2}}"
)


def _instant(value: str) -> datetime:
    return datetime.fromisoformat(value.replace(" utc", "z").replace(" at ", "t").upper())


def _days_since_due(due: str, clock: datetime | None) -> int:
    if due in ("today", "yesterday", "tomorrow"):
        return {"today": 0, "yesterday": 1, "tomorrow": -1}[due]
    if due.endswith(" ago"):
        return _number(due.split()[0])
    if clock is None:
        raise ValueError("absolute due date needs a fixed clock")
    date = _instant(due)
    if date.tzinfo is not None:
        if clock.tzinfo is None:
            raise ValueError("consistent timezone required")
        clock = clock.astimezone(date.tzinfo)
    return (clock.date() - date.date()).days


def _compare(value: str, clock: datetime | None) -> str:
    if not clock:
        raise ValueError("absolute time needs a fixed clock")
    date = _instant(value)
    if len(value) == 10:
        return "past" if date.date() < clock.date() else "equal" if date.date() == clock.date() else "future"
    return "past" if date < clock else "equal" if date == clock else "future"


def _relation(given: str, when: str) -> str | None:
    """Compare the event with the fixture clock, ignoring unrelated dates."""
    clocks = {_instant(value) for value in _CLOCK.findall(given)}
    if len(clocks) > 1:
        raise ValueError("conflicting clocks")
    clock = next(iter(clocks), None)
    setup = given + " " + when
    positions: set[str] = set()
    validity = bool(_VALIDITY.search(setup))
    for event in _EVENT.finditer(setup):
        if validity and not _VALIDITY.search(event["role"]) and event["role"] != "dated":
            continue
        if value := event["absolute"]:
            positions.add(_compare(value, clock))
        elif event.lastgroup:
            positions.add(event.lastgroup)
    if not validity and not positions:
        remaining = _CLOCK.sub("", setup)
        for match in re.finditer(_ISO, remaining):
            if re.search(r"\b(?:issued|created|recorded)(?: on)? $", remaining[: match.start()]):
                continue
            if ":" in match.group() or _SCHEDULE.match(remaining, match.start()):
                positions.add(_compare(match.group(), clock))
    if _BOUNDARY.search(when):
        return "equal"
    if _AFTER.search(when):
        return "past"
    if _BOUNDARY.search(given):
        positions.add("equal")
    if _EXPIRED.search(setup) or _AFTER.search(given):
        if "future" in positions:
            raise ValueError("expired event is in the future")
        if not positions:
            return "past"
    if len(positions) > 1:
        raise ValueError("separate the temporal examples")
    return positions.pop() if positions else None


def _outcome(result: str, when: str = "") -> str | None:
    if re.search(r"\b(?:not|never) (?:be )?(?:den[yi]|reject|refus|block)", result):
        return None
    deadline_rejection = bool(
        re.search(r"\b(?:registration|cancellation) deadline has passed\b", result)
        and re.search(r"\bno (?:registration|cancellation) is (?:created|recorded|made)\b", result)
        and re.search(r"\b(?:register|sign up|enroll)\w*\b", when)
    )
    if deadline_rejection:
        return "deny"
    denied = bool(_DENY.search(result) or deadline_rejection)
    affirmative = re.sub(r"\b(?:a|the|this|that) permit\b", "", _DENY.sub("", result))
    granted = bool(_GRANT.search(affirmative) or re.search(r"\brecord(?:ed)? approval\b", affirmative))
    if denied == granted:
        return None
    return "deny" if denied else "grant"


def time_errors(slices: list[dict[str, Any]], requirements: dict[str, str] | None = None) -> list[str]:
    policies = {rid: _required_examples(text.casefold()) for rid, text in (requirements or {}).items()}
    overdue = {
        rid: days for rid, text in (requirements or {}).items() if (days := overdue_days(text.casefold())) is not None
    }
    overdue_missing = {rid: {days - 1, days} for rid, days in overdue.items()}
    missing = {rid: needed.copy() for rid, needed in policies.items()}
    errors = []
    for issue in slices:
        traces = policies.keys() & issue.get("traces", [])
        inclusive = any("inclusive" in policies[rid] for rid in traces)
        for idx, case in enumerate(issue["acceptance"], 1):
            parts = re.split(r"\b(?:when|then)\b", case.casefold(), maxsplit=2)
            if len(parts) != 3:
                continue
            given, when, result = parts
            context = f"{issue['id']} criterion {idx}"
            try:
                due = _DUE_DATE.search(given)
                status_traces = overdue.keys() & traces
                status = list(_OVERDUE_RESULT.finditer(result))
                observes_due_status = (
                    due
                    and _STATUS_ACTION.search(when)
                    and not _VALIDITY.search(given + when)
                    and (status_traces or status and not _DENY.search(result))
                )
                if due and observes_due_status:
                    clocks = {_instant(value) for value in _CLOCK.findall(given)}
                    if len(clocks) > 1:
                        raise ValueError("conflicting clocks")
                    days_past = _days_since_due(due["due"], next(iter(clocks), None))
                    for rid in sorted(status_traces):
                        marked = days_past >= overdue[rid]
                        if not _DENY.search(result) and status:
                            outcomes = {not bool(m["negative"] or m["status_negative"]) for m in status}
                            if outcomes == {marked}:
                                overdue_missing[rid].discard(days_past)
                                continue
                        expected = "overdue" if marked else "not overdue"
                        errors.append(f"{context} show the item as {expected} at this due-date offset ({rid})")
                    continue
                # Ordinary dates and historical timestamps are fixture data. Check
                # clock relationships only when an approved trace has a temporal
                # policy, or the scenario itself explicitly describes expiry.
                if not any(policies.get(rid) for rid in traces) and not (
                    _EXPLICIT_EXPIRY.search(given + when)
                    or _EXPIRED.search(given + when)
                    or _SCHEDULE.search(given + when)
                    or _RELEVANT_SCHEDULE.search(given + when)
                ):
                    continue
                relation = _relation(given, when)
            except (ValueError, TypeError):
                dates = ", ".join(re.findall(_ISO, given + when))
                errors.append(f"{context} {dates} use an explicit relative time or consistent fixed clock")
                continue
            outcome = _outcome(result, when)
            if relation == "equal" and inclusive:
                relation = "inclusive"
            if relation in ("past", "equal") and outcome != "deny":
                errors.append(f"{context} show a denial for an expired or boundary case")
                continue
            if relation == "inclusive" and outcome != "grant":
                errors.append(f"{context} show the approved inclusive boundary")
            if relation and _VALIDITY.search(given + when):
                expected = "grant" if relation in ("future", "inclusive") else "deny"
                if outcome == expected:
                    for rid in traces:
                        missing[rid].discard(relation)
    labels = {
        "future": "future success",
        "past": "expired denial",
        "equal": "denial at expiry",
        "inclusive": "success at expiry",
    }
    for rid, remaining in missing.items():
        for key in sorted(remaining):
            errors.append(f"{rid} add a separate {labels[key]} example")
    for rid, remaining_days in overdue_missing.items():
        for days in sorted(remaining_days):
            position = "at" if days == overdue[rid] else "immediately before"
            errors.append(f"{rid} show overdue status {position} the {overdue[rid]}-day due-date boundary")
    return errors
