"""Conservative checks on generated scenarios. Semantic review remains mandatory."""

import re
from typing import Any

from .authority import Grant, _forms, _noun, base_resource, grants
from .temporal import overdue_days
from .temporal import time_errors as time_errors

_OPERATIONS = {
    "create": r"creat(?:e|es|ing)|add(?:s|ing)?",
    "edit": r"edit(?:s|ing)?|updat(?:e|es|ing)|modif(?:y|ies|ying)|chang(?:e|es|ing)",
    "delete": r"delet(?:e|es|ing)|remov(?:e|es|ing)",
    "cancel": r"cancel(?:s|ling|ing)?",
    "withdraw": r"withdraw(?:s|ing)?",
}
_OWNER = re.compile(r"\b(?:their (?:own )?|my |one's own |owned by|owner.only|only the owner|own records?\b)")
_MANAGE = re.compile(r"\b(?:manage[sd]?|maintain[sd]?|management|maintaining|managing)\b")
_DENY = re.compile(
    r"\b(?:denied|deny|denies|refused|reject\w*|forbid\w*|block\w*|prevent\w*|cannot|not allowed|403|401)\b"
)
_PASSIVE_RESTRICTION = re.compile(
    r"(?:^|[.;])\s*(?:the )?(?P<resource>[\w -]+?) (?:is|are|must|may) "
    r"(?:[^.;]*? and )?(?:never|not) (?:be )?"
    r"(?P<operation>created|added|edited|updated|modified|changed|removed|deleted|cancelled|withdrawn) "
    r"by (?:the )?(?P<actor>[\w -]+)(?=\s*[.;]|$)"
)
_PASSIVE_OPERATIONS = {
    "created": "create", "added": "create", "edited": "edit", "updated": "edit",
    "modified": "edit", "changed": "edit", "removed": "delete", "deleted": "delete",
    "cancelled": "cancel", "withdrawn": "withdraw",
}  # fmt: skip
_READ = r"access(?:es|ing)?|view(?:s|ing)?|read(?:s|ing)?|see(?:s|ing)?|request(?:s|ing)?|retrieve(?:s|ing)?"
_NO_DISCLOSURE = re.compile(
    r"\b(?:no (?:[\w-]+ ){0,3}(?:data|records?|information) (?:is |are )?(?:returned|displayed|shown|disclosed)"
    r"|(?:returns?|shows?|displays?) no (?:[\w-]+ ){0,3}(?:data|records?|information))\b"
)
_UNAVAILABLE_RULE = re.compile(
    r"\bprevent unavailable (?P<resource>[\w -]+?) from being "
    r"(?P<operation>issued|booked|reserved|assigned|allocated|rented|ordered)\b"
)
_AVAILABILITY_ACTIONS = {
    "issued": r"issu(?:e|es|ing)", "booked": r"book(?:s|ing)?", "reserved": r"reserv(?:e|es|ing)",
    "assigned": r"assign(?:s|ing)?", "allocated": r"allocat(?:e|es|ing)",
    "rented": r"rent(?:s|ing)?", "ordered": r"order(?:s|ing)?",
}  # fmt: skip
_UNAVAILABLE = re.compile(r"\b(?:unavailable|(?:no|zero|0) available|fully booked|out of stock)\b")
_NO_ALLOCATION = re.compile(
    r"\b(?:no (?:state )?changes?|no (?:[\w-]+ ){0,3}(?:records?|bookings?|reservations?) "
    r"(?:is |are )?(?:created|made|stored|recorded)|"
    r"(?:is|are) not (?:issued|booked|reserved|assigned|allocated|rented|ordered))\b"
)


def _denied_read(grant: Grant, scenario: tuple[str, str, str]) -> bool:
    given, when, then = scenario
    # Explicit differing fixture identities are equivalent to "another user's".
    identifier = r"""\bid\s+["']?([\w-]+)"""
    actor_ids = re.findall(identifier, given)
    target_ids = re.findall(identifier, when)
    other_owner = re.search(
        r"\b(?:another|different|non[- ]owner|someone else['’]s|mismatched|not owned)\b", given + when
    )
    mismatch = len(actor_ids) == len(target_ids) == 1 and actor_ids != target_ids
    plain_result = _NO_DISCLOSURE.sub("", then)
    return bool(
        (other_owner or mismatch)
        and grant.attempts(given, when, _READ)
        and _DENY.search(then)
        and not re.search(r"\b(?:not|never) (?:denied|blocked|rejected)\b", then)
        and _NO_DISCLOSURE.search(then)
        and not re.search(r"\b(?:returned|shown|displayed|disclosed)\b", plain_result)
    )


def _blocked_unavailable(actors: list[Grant], pattern: str, scenario: tuple[str, str, str]) -> bool:
    given, when, then = scenario
    return bool(
        _UNAVAILABLE.search(given)
        and any(actor.attempts(given, when, pattern) for actor in actors)
        and (_DENY.search(then) or re.search(r"\bunavailable (?:message|error)\b", then))
        and _NO_ALLOCATION.search(then)
        and not re.search(r"\b(?:but|however|nonetheless|anyway|still (?:issues|books|allocates))\b", then)
    )


def operations(text: str) -> set[str]:
    return {name for name, pattern in _OPERATIONS.items() if re.search(rf"\b(?:{pattern})\b", text)}


def _clarification_subject(requirement: dict[str, Any], area: str) -> tuple[str, str] | None:
    """Only use subjects of supported actions, never a whole prefix as a role."""
    text = requirement["text"].casefold()
    evidence = [e["quote"].casefold() for e in requirement.get("evidence", [])] or [text]
    patterns = {"manage": r"manages?|maintains?"}
    if area == "core_access":
        patterns.update(_OPERATIONS, read=_READ)
    for clause in re.split(r"[.;\n]", text):
        if area == "core_access" and not (_OWNER.search(clause) or _RESTRICTED.search(clause)):
            continue
        for grant in grants(clause, patterns):
            actor = grant.actor
            # A noun phrase must directly govern this operation in the requirement
            # and the quoted source. Don't inherit an actor from another clause.
            if not re.fullmatch(r"[a-z][\w-]*(?: [a-z][\w-]*){0,2}", actor):
                continue
            if re.search(r"\b(?:who|which|that|where|when|if|after|before|all|any|to|of|for|a|an|the|and|or)\b", actor):
                continue
            role = _forms(actor)
            subject = re.compile(
                rf"(?:^|[.,;:]|\b(?:where|that|and|or|while))\s*(?:only )?(?:the |an? )?{role}\s+"
                rf"(?:(?:can|may|must|should|will|are allowed to)\s+)?(?:only )?(?:{patterns[grant.operation]})\b"
            )
            if not subject.search(clause) or not any(
                subject.search(q) and grant in grants(q, patterns) for q in evidence
            ):
                continue
            return actor, grant.resource
    return None


_RESTRICTED = re.compile(r"\b(?:only|restricted|private|permissions?|authorize[sd]?)\b")


def decision_hints(requirements: list[dict[str, Any]]) -> dict[str, list[str]]:
    hints: dict[str, list[str]] = {}
    for r in requirements:
        if r.get("status") in {"proposed", "assumed"}:
            continue
        text = r["text"].casefold()
        if r.get("area") != "core_lifecycle" and (
            _clarification_subject(r, "core_lifecycle") or len(operations(text)) > 1
        ):
            hints.setdefault("lifecycle", []).append(r["id"])
        if r.get("area") != "core_access" and (_OWNER.search(text) or _RESTRICTED.search(text)):
            hints.setdefault("access", []).append(r["id"])
    return hints


def unresolved_decisions(requirements: list[dict[str, Any]], existing: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Create targeted gap drafts when material lifecycle or control policy is absent."""
    known = {(g.get("area"), rid) for g in existing for rid in g.get("requirement_ids", ())}
    known.update((g.get("area"), g["resolved_by"]) for g in existing if g.get("resolved_by"))
    drafts: list[dict[str, Any]] = []
    for requirement in requirements:
        if requirement.get("status") in {"proposed", "assumed"}:
            continue
        rid = requirement["id"]
        lifecycle = _clarification_subject(requirement, "core_lifecycle")
        if lifecycle and ("core_lifecycle", rid) not in known:
            actor, resource = lifecycle
            drafts.append(
                {
                    "area": "core_lifecycle",
                    "title": f"Lifecycle policy for {resource}",
                    "kind": "ambiguous",
                    "why": f"Management of {resource} does not state which changes {actor} may make.",
                    "blocking": True,
                    "impact": 4,
                    "requirement_ids": [rid],
                    "ask": (
                        f"Which changes may {actor} make to {resource} after creation, "
                        "and what happens to related records?"
                    ),
                    "recommend": "Ask the client to confirm the permitted changes and their observable effects.",
                }
            )
        access = _clarification_subject(requirement, "core_access")
        if access and ("core_access", rid) not in known:
            actor, resource = access
            drafts.append(
                {
                    "area": "core_access",
                    "title": f"Control of {resource}",
                    "kind": "ambiguous",
                    "why": f"The requirement restricts {resource} but does not state how {actor} proves control.",
                    "blocking": True,
                    "impact": 4,
                    "requirement_ids": [rid],
                    "ask": (
                        f"How does {actor} prove control of {resource}, and what happens "
                        "when proof is missing or belongs to another actor?"
                    ),
                    "recommend": (
                        f"Require approved proof tied to the particular {resource} and "
                        "preserve it when access is denied."
                    ),
                }
            )
    unique = {}
    for draft in drafts:
        key = (draft["area"], draft["ask"])
        if key in unique:
            unique[key]["requirement_ids"].extend(draft["requirement_ids"])
        else:
            unique[key] = draft
    return list(unique.values())


def permitted_text(text: str) -> str:
    return ".".join(
        re.split(r"\b(?:without|except|no)\b", re.split(r":\s+", clause, maxsplit=1)[-1])[0]
        for clause in re.split(r"[.;]", text.casefold())
    )


_VALIDATION = re.compile(
    r"\b(?:reject|deny|block)s? (?:an? )?((?:invalid|missing|empty|duplicate|blank|malformed) [\w-]+)"
    r"(?: (?:without (?:losing|changing|overwriting)|and (?:preserve|retain|keep)) (?:the )?([\w-]+))?"
)


def _recovered(condition: str, preserved: str | None, approved: list[Grant], scenario: tuple[str, str, str]) -> bool:
    given, when, then = scenario
    if not re.search(rf"\b{condition.removesuffix('s')}s?\b", given + when):
        return False
    action = when.partition(" with ")[0]
    if not any(g.attempts(given, action, _OPERATIONS[g.operation]) for g in approved):
        return False
    if not _DENY.search(then) or re.search(r"\b(?:not|but|lost|deleted|removed)\b", then):
        return False
    if not preserved:
        return True
    return bool(
        re.search(
            rf"\b(?:{preserved} (?:is|remains?|stays?) (?:intact|preserved|unchanged|retained|available)"
            rf"|(?:preserve|keep|retain)s? (?:the )?{preserved})\b",
            then,
        )
    )


def lifecycle_permissions(
    scopes: dict[str, str], *, handoff: bool = False
) -> tuple[dict[str, list[Grant]], dict[str, list[Grant]], dict[str, list[Grant]]]:
    approvals = {rid: grants(scope, _OPERATIONS, handoff=handoff) for rid, scope in scopes.items()}
    prohibited = {rid: grants(scope, _OPERATIONS, prohibited=True, handoff=handoff) for rid, scope in scopes.items()}
    if handoff:
        for rid, scope in scopes.items():
            prohibited[rid].extend(
                Grant(_noun(m["actor"].strip()), _PASSIVE_OPERATIONS[m["operation"]], _noun(m["resource"].strip()))
                for m in _PASSIVE_RESTRICTION.finditer(scope)
            )
    # Legacy management-only approvals need an observable edit, never an
    # inferred removal. An explicit decision for the same actor and target
    # takes precedence, including a create-only decision on another trace.
    resource = base_resource if handoff else str
    explicit = {(g.actor, resource(g.resource)) for items in approvals.values() for g in items}
    managed = {
        rid: [
            g
            for g in grants(
                re.sub(r"\bsuppl(?:y|ies) and (?=maintain)", "", scope) if handoff else scope,
                {"edit": _MANAGE.pattern},
            )
            if (g.actor, resource(g.resource)) not in explicit
        ]
        for rid, scope in scopes.items()
    }
    return approvals, managed, prohibited


def behavior(state: dict[str, Any], required: set[str]) -> tuple[list[str], list[str]]:
    lifecycle, ownership = [], []
    scopes = {r["id"]: permitted_text(r["text"]) for r in state["requirements"] if r["id"] in required}
    approvals, managed, prohibited = lifecycle_permissions(scopes, handoff=True)
    status_management: dict[str, list[Grant]] = {}
    if any(overdue_days(text) is not None for text in scopes.values()):
        for rid, group in managed.items():
            status_management[rid] = [g for g in group if g.resource.startswith("overdue ")]
            managed[rid] = [g for g in group if g not in status_management[rid]]
    forbidden = [grant for group in prohibited.values() for grant in group]
    scenarios_by_id: dict[str, list[tuple[str, str, str]]] = {rid: [] for rid in required}
    for issue in state["slices"]:
        traced = required.intersection(issue["traces"])
        allowed = [grant for rid in traced for grant in approvals[rid] + managed[rid]]
        allowed.extend(Grant(g.actor, "create", g.resource) for rid in traced for g in managed[rid])
        for case in issue["acceptance"]:
            parts = re.split(r"\b(?:when|then)\b", case.casefold(), maxsplit=2)
            if len(parts) != 3:
                continue
            given, when, then = parts
            for rid in traced:
                scenarios_by_id[rid].append((given, when, then))
            if not operations(when):
                continue
            restrictions = [g for g in forbidden if g.attempts(given, when, _OPERATIONS[g.operation])]
            blocked = [g for g in restrictions if g.condition_matches(given, when, _OPERATIONS[g.operation])]
            if blocked:
                if not all(g.preserves_on_denial(then, given, when, _OPERATIONS[g.operation]) for g in blocked):
                    lifecycle.append(f"{issue['id']} deny {when.strip(' ,')} without changing the resource")
                continue
            if _DENY.search(then):
                continue
            if not any(
                grant.demonstrates(given, when, then, _OPERATIONS[grant.operation]) for grant in allowed
            ) or not all(g.condition_matches(given, when, _OPERATIONS[g.operation], absent=True) for g in restrictions):
                lifecycle.append(
                    f"{issue['id']} show a single approved action and observable result for {when.strip()}"
                )
    for r in state["requirements"]:
        rid = r["id"]
        if rid not in required:
            continue
        scenarios = scenarios_by_id[rid]
        text = scopes[rid]
        approved = approvals[rid]
        if re.search(r"\b(?:student|user|account) id must match\b", text) and re.search(
            r"\bif it does not match\b", text
        ):
            mismatch_denial = any(
                bool(
                    re.search(r"\b(?:student|user)\b", given + when)
                    and re.search(r"\b(?:cancel\w*)\b.*\bregistration\b", when)
                    and re.search(r"\b(?:another|mismatch|different|non[- ]owner)\b", given + when)
                    or len(ids := re.findall(r"\bid\s+[\"']?([\w-]+)", given + " " + when)) >= 2
                    and len(set(ids)) > 1
                )
                and _DENY.search(then)
                and re.search(r"\b(?:no changes?|unchanged|remains? (?:the )?same)\b", then)
                for given, when, then in scenarios
            )
            if not mismatch_denial:
                lifecycle.append(f"{rid} show denial for a mismatched student ID and preserve the registration")
        if unavailable := _UNAVAILABLE_RULE.search(text):
            resource = _noun(unavailable["resource"])
            pattern = _AVAILABILITY_ACTIONS[unavailable["operation"]]
            actors = [
                g
                for scope in scopes.values()
                for g in grants(scope, {"allocate": pattern}, handoff=True)
                if g.resource == resource
            ]
            if actors and not any(_blocked_unavailable(actors, pattern, case) for case in scenarios):
                lifecycle.append(f"{rid} show the unavailable {resource} attempt is blocked without creating a record")
        if _OWNER.search(text) and re.search(r"\b(?:only|restricted|private)\b", text):
            for grant in grants(text, {"read": _READ}, handoff=True):
                if not any(_denied_read(grant, case) for case in scenarios):
                    ownership.append(
                        f"{rid} show denial without disclosure when {grant.actor} "
                        f"requests another owner's {grant.resource}"
                    )
        for grant in approved + managed[rid]:
            if not any(grant.demonstrates(g, w, t, _OPERATIONS[grant.operation]) for g, w, t in scenarios):
                lifecycle.append(f"{rid} show {grant.actor} {grant.operation} {grant.resource} and the result")
        for grant in prohibited[rid]:
            if not any(
                grant.condition_matches(g, w, _OPERATIONS[grant.operation])
                and grant.preserves_on_denial(t, g, w, _OPERATIONS[grant.operation])
                for g, w, t in scenarios
            ):
                lifecycle.append(f"{rid} show denial when {grant.actor} tries to {grant.operation} {grant.resource}")
        for grant in status_management.get(rid, []):
            status = Grant(grant.actor, "edit", grant.resource)
            if not any(
                status.attempts(g, w, r"view(?:s|ing)?|list(?:s|ing)?|inspect(?:s|ing)?|review(?:s|ing)?")
                and re.search(r"\boverdue\b", t)
                and not _DENY.search(t)
                for g, w, t in scenarios
            ):
                lifecycle.append(f"{rid} show {grant.actor} viewing {grant.resource} with an observable status")
        if approved:
            for condition, preserved in _VALIDATION.findall(r["text"].casefold()):
                if not any(_recovered(condition, preserved, approved, case) for case in scenarios):
                    lifecycle.append(
                        f"{rid} show rejection of {condition}" + (f" and preserve {preserved}" if preserved else "")
                    )
        protected = [
            g
            for g in approved
            if g.operation != "create" and (_OWNER.search(g.policy) or r.get("area") == "core_access")
        ]
        if not approved and (_OWNER.search(text) or r.get("area") == "core_access"):
            policy_actions = re.sub(r"\"[^\"]*\"|'[^']*'", "", text)
            for op in sorted(operations(policy_actions) - {"create", *(g.operation for g in prohibited[rid])}):
                ownership.append(f"{rid} clarify the actor and resource for {op}")
        for grant in protected:
            pattern = _OPERATIONS[grant.operation]
            policy = r["text"].casefold() if len(protected) == 1 else grant.policy
            peers = [
                g for g in approved if g != grant and (g.operation, g.resource) == (grant.operation, grant.resource)
            ]
            outcomes = set()
            for g, w, t in scenarios:
                if not grant.targets(w, pattern):
                    continue
                if _DENY.search(t):
                    if grant.denied(g, w, t, pattern, policy):
                        outcomes.add("deny")
                    elif grant.attempts(g, w, pattern) or not peers:
                        outcomes.add("unsafe")
                elif grant.authorized(g, w, t, pattern, policy):
                    outcomes.add("allow")
                elif not any(peer.attempts(g, w, pattern) for peer in peers):
                    outcomes.add("unsafe")
            if outcomes != {"allow", "deny"}:
                ownership.append(
                    f"{rid} {grant.operation} {grant.resource} needs approved proof of control by {grant.actor} "
                    "and denial without state change for failed proof or a non-owner. Clarify policy"
                )
    return lifecycle, ownership


_PREPARED = re.compile(
    r"\b(?:published|configured|created|approved|provisioned|uploaded|imported|registered|submitted|"
    r"activated|issued|deployed|installed|released|processed|completed|authorized)\b"
)
# A fixture must describe the prepared resource itself. Split coordinated
# prerequisites before matching so one actor cannot supply another object's state.
_SETUP_BOUNDARY = re.compile(
    r"[,;.\n]|\b(?:and|or|plus|with|after|before|once|while|but|who|that|which|whose|where|having)\b"
)
_FIXTURE_PHRASE = re.compile(
    r"(?:(?:a|an|the) )?(?:"
    r"(?:seeded|stubbed|preloaded|mocked|fixture|seed) (?P<after>[\w -]+)"
    r"|(?P<before>[\w -]+) (?:fixtures?|is seeded|is preloaded))"
)
_WORKFLOW = re.compile(r"\b(?:has|had|have|was|were|by|via|through|using|from|not|without|never)\b")


def _setup(case: str) -> tuple[list[str], str]:
    parts = re.split(r"\b(?:when|then)\b", case.casefold(), maxsplit=2)
    given = re.sub(r"^\s*given\s*:?[ \t]*", "", parts[0].strip())
    phrases = [part.strip() for part in _SETUP_BOUNDARY.split(given) if part.strip()]
    action = re.sub(r"^\s*:\s*", "", parts[1]) if len(parts) == 3 else ""
    return phrases, action.strip(" .,")


def _fixture_resource(phrase: str) -> str | None:
    match = _FIXTURE_PHRASE.fullmatch(phrase)
    if not match or _WORKFLOW.search(phrase):
        return None
    resource = match["after"] or match["before"]
    # A prepared state may qualify a fixture noun. A verb following an
    # actor could require actual work, so it cannot prove independence.
    resource = _PREPARED.sub("", resource, count=1).strip() if _PREPARED.match(resource) else resource
    if not resource or _PREPARED.search(resource):
        return None
    return resource.split()[-1]


_QUALITY_ONLY = re.compile(
    r"^(?:the )?(?:interface|ui|layout|screen|page|workflow) (?:should be|must be|is) "
    r"(?:simple|mobile-friendly|easy to use|responsive|accessible|usable)(?:[.!]|$)"
)
_TECHNICAL_STEP = re.compile(
    r"\b(?:migration|schema|table|endpoint|stylesheet|mockup|wireframe|ui shell)\b"
    r".*\b(?:is|are) (?:built|created|defined|configured|styled|deployed|rendered)\b"
    r"|\b(?:tables?|schemas?|endpoints?|stylesheets?|mockups?|wireframes?) exist\b"
)
_BUSINESS_RESULT = re.compile(r"\b(?:display|show|list|return|persist|record|confirm|include|render|reject|deny)\w*\b")


def executable_slice(issue: dict[str, Any], requirements: dict[str, str]) -> bool:
    """Catch layer-only tasks even if they explicitly claim multiple layers."""
    texts = [requirements.get(rid, "") for rid in issue["traces"]]
    quality_only = bool(texts) and all(_QUALITY_ONLY.match(text.casefold()) for text in texts)
    for case in issue["acceptance"]:
        parts = re.split(r"\b(?:when|then)\b", case.casefold(), maxsplit=2)
        if len(parts) != 3 or not parts[1].strip(" .,:") or not parts[2].strip(" .,:"):
            continue
        _, _, result = parts
        if _TECHNICAL_STEP.search(result):
            continue
        if not quality_only:
            return True
        phrases, _ = _setup(case)
        if (issue["depends_on"] or any(_fixture_resource(p) for p in phrases)) and _BUSINESS_RESULT.search(result):
            return True
    return False


def _mentions_issue(phrases: list[str], ids: set[str]) -> bool:
    return any(
        re.search(rf"\b(?:slice|issue|story)\s+{re.escape(sid.casefold())}(?!\w)", part)
        for sid in ids
        for part in phrases
    )


def seeded(case: str, ids: set[str]) -> bool:
    phrases, action = _setup(case)
    resources = {_fixture_resource(part) for part in phrases}
    if not resources or None in resources or _mentions_issue(phrases, ids):
        return False
    # Elliptical passive steps refer to the fixture. For an explicit
    # object, retain the edge unless the fixture names that object.
    return bool(re.fullmatch(r"[\w-]+ed", action)) or action.split(" ")[-1] in resources


def tracer_errors(slices: list[dict[str, Any]]) -> list[str]:
    errors = []
    if not slices:
        return ["Missing first tracer"]
    first = slices[0]
    if (
        not first["tracer"]
        or first["depends_on"]
        or any(x["tracer"] for x in slices[1:])
        or (any(re.fullmatch(r"S\d+", x["id"]) for x in slices) and first["id"] != "S0")
    ):
        errors.append("Put the sole tracer first (S0 for numbered slices), with depends_on=[] and fixture setup")
    seen: set[str] = set()
    for x in slices:
        if set(x["depends_on"]) - seen:
            errors.append(f"{x['id']} can depend only on earlier issues")
        seen.add(x["id"])
    later = {x["id"] for x in slices[1:]}
    for case in first["acceptance"]:
        phrases, _ = _setup(case)
        if _mentions_issue(phrases, later) or any(
            _PREPARED.search(part) and not _fixture_resource(part) for part in phrases
        ):
            errors.append(
                f"{first['id']} replace upstream work in Given with an explicit seeded fixture. No later dependency"
            )
            break
    return errors
