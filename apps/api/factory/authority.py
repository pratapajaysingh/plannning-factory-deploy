"""Conservative English action/target matching for handoff examples."""

import re
from dataclasses import dataclass, field


def _noun(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    return word if word.endswith("ss") else word.removesuffix("s")


def _forms(noun: str) -> str:
    word = re.escape(noun)
    return rf"{word[:-1]}(?:y|ies)" if noun.endswith("y") else rf"{word}s?"


_DETERMINER = r"(?:(?:their|his|her|my|our|the|an?|this|that|own|any|another|[\w-]+['’]s|someone else['’]s)\s+)*"
_CREDENTIAL = r"receipt|token|code|credential|key|link|signature|certificate|passphrase|pin|password|proof"
_UNRESOLVED = re.compile(r"\b(?:undecided|unresolved|unknown|unspecified|tbd|to be (?:decided|confirmed))\b")
_MODAL = r"are allowed to|can(?:not|['’]t)?|may|must(?:n['’]t)?|should|will"
_NEGATED = re.compile(r"\b(?:cannot|can['’]t|mustn['’]t|not|never)\b")
_RESULTS = {
    "create": r"created|added|saved|stored|persisted|visible|appears?|persists?",
    "delete": r"deleted|removed|disappears?|gone|no longer (?:exists?|visible)",
    "edit": r"updated|edited|changed|saved|stored|persisted|persists?|modified",
    "cancel": r"cancelled|canceled",
    "withdraw": r"withdrawn|removed|disappears?",
}
_VALUE = r"\"[^\"\n]+\"|'[^'\n]+'"
_ID = rf"(?:\s+(?:id\s+)?(?P<identifier>{_VALUE}|[\w-]*\d[\w-]*))?"
_QUALIFIER = r"(?:(?:[\w-]+(?: [\w-]+){0,3} )?to|with|titled|named|called|as|by|via|using|for|in|from)"
_SECOND_ACTION = re.compile(
    r"\b(?:and|but|then|also|or|after which)\s+(?:(?:also|it|they|(?:[\w-]+ ){1,4}(?:is|are)) )?"
    r"(?:add|creat|edit|updat|modif|chang|delet|remov|cancel|withdraw|reset|overwrit|revert|rollback)\w*\b"
    r"|\b(?:but|instead|however|roll(?:s|ed)? back|revert\w*)\b"
)
_PRESERVED = r"(?:(?:is|remains?|stays?) )?(?:unchanged|intact|unmodified|untouched|exactly the same)"
_CONDITION = re.compile(
    r"\b(?:while|when|if) (?:it|they|the [\w -]+?) (?:has|have|contains?) (.+)"
    r"|\bthat (?:has|have|contains?) (.+)"
)


def base_resource(resource: str) -> str:
    # "Exhibit details" and "exhibit record" describe the same affected exhibit.
    return re.sub(r" (?:detail|record)$", "", resource)


def _resource_forms(resource: str) -> str:
    if resource.endswith((" detail", " record")):
        return rf"{_forms(base_resource(resource))}(?: details?| records?)?"
    return _forms(resource)


def _plain(text: str) -> str:
    return re.sub(_VALUE, '""', text)


def _identifier(match: re.Match[str]) -> str | None:
    value = match.groupdict().get("identifier")
    return value.strip("\"'") if value else None


@dataclass(frozen=True)
class Grant:
    actor: str
    operation: str
    resource: str
    policy: str = field(default="", compare=False)

    def targets(self, when: str, pattern: str) -> bool:
        return bool(re.search(rf"\b(?:{pattern})\s+{_DETERMINER}{_resource_forms(self.resource)}\b", when))

    def _action(self, given: str, when: str, pattern: str) -> re.Match[str] | None:
        """Resolve a single action, including a seeded object's pronoun."""
        actor = _forms(self.actor)
        resource = _resource_forms(self.resource)
        subject = rf"(?:{_DETERMINER}{actor})"
        if re.search(
            rf"(?:^\s*given|\band|\bowned by)\s+{_DETERMINER}(?:(?:verified|seeded|signed-in)\s+)?{actor}\b", given
        ):
            subject = rf"(?:{subject}|they|he|she)"
        target = rf"{_DETERMINER}{resource}"
        if re.search(rf"\b{resource}\b", given):
            target = rf"(?:{target}|it|them)"
        action = when.strip(" ,.")
        if _SECOND_ACTION.search(_plain(action)):
            return None
        return re.fullmatch(
            rf"{subject} (?:(?:attempts?|tries) to )?(?:{pattern}) {target}{_ID}(?: {_QUALIFIER} .+)?", action
        )

    def attempts(self, given: str, when: str, pattern: str) -> bool:
        return self._action(given, when, pattern) is not None

    def demonstrates(self, given: str, when: str, then: str, pattern: str) -> bool:
        match = self._action(given, when, pattern)
        if match is None or not self.observable(then, _identifier(match)):
            return False
        field_change = re.search(rf"\b(?P<field>[\w-]+) to (?P<value>{_VALUE})", when)
        if self.operation == "edit" and field_change:
            return bool(
                re.search(rf"\b{re.escape(field_change['field'])}\b[^.;]*{re.escape(field_change['value'])}", then)
            )
        return True

    def observable(self, then: str, identifier: str | None = None) -> bool:
        resource = _resource_forms(self.resource)
        affected = rf"(?:it|they|{_DETERMINER}(?:new )?{resource}(?: record)?{_ID})"
        if self.operation == "edit":
            affected = rf"(?:{affected}|(?:the |its )?(?:new|updated|edited) [\w-]+|(?:the |its )?changes?)"
        tail = r"(?: (?:with|as|to|in) .+)?"
        if self.operation == "delete":
            tail = r"(?: and no longer (?:appears?|exists?|is visible)(?: in .+)?)?"
        result = then.strip(" ,.")
        match = re.fullmatch(rf"{affected} (?:(?:is|are|has been) )?(?:{_RESULTS[self.operation]}){tail}", result)
        ids = re.findall(rf"\b{resource} id (?P<value>{_VALUE}|[\w-]*\d[\w-]*)", result)
        return bool(
            match
            and (not identifier or _identifier(match) in (None, identifier))
            and (not identifier or all(value.strip("\"'") == identifier for value in ids))
            and not _SECOND_ACTION.search(_plain(result))
            and not re.search(r"\b(?:not|never|unchanged|nothing)\b", _plain(result))
        )

    def condition_matches(self, given: str, when: str, pattern: str, *, absent: bool = False) -> bool:
        match = self._action(given, when, pattern)
        if not match:
            return False
        condition = _CONDITION.search(self.policy)
        if not condition:
            return not absent
        words = (condition[1] or condition[2]).strip().split()
        condition_words = rf"{' '.join(map(re.escape, words[:-1]))} " if len(words) > 1 else ""
        resource = _resource_forms(self.resource)
        target = rf"{resource}{_ID}"
        quantity = r"(?:no|zero|0|without any) " if absent else r"(?:an? |[1-9]\d* )?"
        for fixture in re.finditer(
            rf"\b{target} (?:with|has|having) {quantity}{condition_words}{_forms(_noun(words[-1]))}\b", given
        ):
            if not _identifier(match) or _identifier(fixture) == _identifier(match):
                return True
        return False

    def denied(self, given: str, when: str, then: str, pattern: str, policy: str) -> bool:
        actor = _forms(self.actor)
        resource = _forms(self.resource)
        subject = rf"(?:they|he|she|(?:the |an? |another )?(?:{actor}|non[- ]owner|user))"
        if not re.match(rf"\s*{subject} (?:{pattern})\b", when):
            return False
        outsider = re.search(
            rf"\b(?:(?:another|different|unauthori[sz]ed|wrong|unverified) (?:{actor}|user|owner)|"
            rf"non[- ]owner|not the owner|someone else|another(?: {actor}'s)? {resource})\b",
            given + when,
        )
        invalid = any(
            re.search(rf"\b(?:invalid|missing|expired|wrong|without|no|mismatched) (?:an? )?{proof}\b", given + when)
            for proof in re.findall(rf"\b(?:{_CREDENTIAL})\b", policy)
        )
        return bool((outsider or invalid) and self.preserves_on_denial(then))

    def preserves_on_denial(self, then: str, given: str = "", when: str = "", pattern: str = "") -> bool:
        resource = _resource_forms(self.resource)
        action = self._action(given, when, pattern) if when else None
        identifier = _identifier(action) if action else None
        operation = r"(?:access|request|operation|attempt|action|permission|removal|edit|update|deletion)"
        denial = (
            rf"(?:(?:the )?{operation} (?:is )?)?(?:denied|rejected|blocked|refused|forbidden|prevented|403|401)"
            rf"|(?:the )?(?:system|api|service|application) (?:denies|rejects|blocks|refuses|prevents) "
            rf"(?:the )?{operation}"
        )
        state_unchanged = r"no (?:state )?changes?(?: (?:is|are) made)?|nothing changes"
        unchanged = _PRESERVED
        if self.operation == "delete":
            unchanged = rf"(?:{unchanged}|(?:is )?not (?:deleted|removed))"
        target_unchanged = re.compile(rf"(?:(?:the |this )?{resource}{_ID}|it|(?:the )?state) {unchanged}")
        # Require the entire outcome to be accounted for. A positive preservation
        # clause cannot mask a later mutation, even when other scenarios pass.
        parts = [x.strip() for x in re.split(r"\s*(?:,? and |[,;]\s*|\.\s+)", then.strip(" ,.")) if x.strip()]
        denied = [x for x in parts if re.fullmatch(denial, x)]
        preserved = [
            x
            for x in parts
            if re.fullmatch(state_unchanged, x)
            or (
                (match := target_unchanged.fullmatch(x))
                and (not identifier or _identifier(match) in (None, identifier))
            )
        ]
        condition = _CONDITION.search(self.policy)
        related = rf"(?:the |an? )?{_forms(_noun(condition[1] or condition[2]))} {_PRESERVED}" if condition else r"(?!)"
        return bool(denied and preserved and all(x in denied + preserved or re.fullmatch(related, x) for x in parts))

    def authorized(self, given: str, when: str, then: str, pattern: str, policy: str) -> bool:
        actor = _forms(self.actor)
        resource = _forms(self.resource)
        subject = rf"(?:they|he|she|(?:the |an? )?{actor})"
        action = rf"{subject}\s+(?:{pattern})"
        own = rf"(?:their|his|her|my) (?:own )?{resource}"
        if not re.fullmatch(rf"{action} (?:{own}|(?:the |this )?{resource})", when.strip(" ,.")):
            return False
        if _UNRESOLVED.search(policy) or re.search(
            r"\b(?:not|never|invalid|missing|unverified|another|any|without|wrong|expired)\b", given
        ):
            return False
        affected = rf"(?:it|(?:the |this )?{resource})"
        if self.operation == "edit":
            affected = rf"(?:{affected}|(?:the |its )?(?:new|updated|edited) [\w-]+|(?:the )?changes?)"
        if not re.fullmatch(rf"{affected} (?:(?:is|are|has been) )?(?:{_RESULTS[self.operation]})", then.strip(" ,.")):
            return False

        # A named policy credential must be checked for this actor. Never
        # substitute a generic verified identity for a specified credential.
        credentials = set(re.findall(rf"\b(?:{_CREDENTIAL})\b", policy))
        context = re.sub(r"^\s*given (?:the |an? )?", "", given.strip(" ,."))
        if credentials:
            if len(credentials) != 1:
                return False
            proof = credentials.pop()
            check = rf"(?:matching|valid|verified) {proof}"
            return bool(
                re.fullmatch(
                    rf"{actor} (?:with|presents?|provides?|has) (?:an? |the )?{check}"
                    rf"(?: for (?:the |this )?{resource})?",
                    context,
                )
                and (re.search(rf"\b{own}\b", when) or re.search(rf"\b{resource}$", context))
            )

        relationship = rf"{actor} (?:(?:who )?owns|is the (?:verified )?owner of) (?:the |this )?{resource}"
        return bool(
            re.fullmatch(relationship, context)
            or re.fullmatch(rf"(?:seeded )?{resource} (?:is )?owned by (?:the |an? )?{actor}", context)
            or (re.fullmatch(rf"verified {actor}", context) and re.search(rf"\b{own}\b", when))
        )


def grants(text: str, patterns: dict[str, str], *, prohibited: bool = False, handoff: bool = False) -> list[Grant]:
    """Bind verbs within each actor's clause, including coordinated verbs with a shared object."""
    verbs = "|".join(f"(?:{pattern})" for pattern in patterns.values())
    action = re.compile("|".join(rf"\b(?P<{op}>{p})\b" for op, p in patterns.items()))
    actor_boundary = re.compile(
        rf"(?:,\s*(?:(?:and|or|but)\s+)?|\b(?:and|or|but|while|whereas)\s+)"
        rf"(?=(?:(?!(?:{verbs}|{_MODAL}|and|or|not|never)\b)[\w-]+\s+){{1,5}}"
        rf"(?:(?:{_MODAL})\s+)?(?:(?:only|not|never)\s+)*(?:{verbs})\b)"
    )
    result = []
    actors: list[str] = []
    for sentence in re.split(r"[.;]", text):
        # Quoted UI copy can contain action words (for example, "You cannot
        # cancel this registration"). It describes the outcome, not a separate
        # permission clause.
        sentence = re.sub(r"\"[^\"]*\"|'[^']*'", "", sentence)
        # Mock and archived integrations store a question label before the actual answer.
        body = re.split(r":\s+", sentence, maxsplit=1)[-1].strip()
        clauses = []
        start = 0
        for boundary in actor_boundary.finditer(body):
            if action.search(body, start, boundary.start()):
                clauses.append(body[start : boundary.start()])
                start = boundary.end()
        clauses.append(body[start:])
        for clause in clauses:
            matches = list(action.finditer(clause))
            if not matches:
                continue
            prefix = re.split(r"\b(?:where|that)\b", clause[: matches[0].start()])[-1].strip()
            prefix = re.sub(r"^only\s+", "", prefix)
            subject = re.split(rf"\b(?:{_MODAL}|only|not|never)\b", prefix, maxsplit=1)[0].strip()
            subject = re.sub(r"^(?:and|or|but)\s+", "", subject)
            if subject in {"and", "or", "but"}:
                subject = ""
            # Attribute lists and coordinated action phrases can precede the
            # grammatical actor; stop the actor at those verbs.
            subject = re.split(
                r"\b(?:provide\w*|supply\w*|set\w*|enter\w*|select\w*|create\w*|edit\w*|"
                r"update\w*|modify\w*|change\w*|delete\w*|remove\w*|cancel\w*|withdraw\w*)\b",
                subject,
                maxsplit=1,
            )[0].strip()
            if subject and subject not in {"they", "he", "she"}:
                roles = [
                    re.sub(r"^(?:(?:the|an?|both)\s+)+", "", role.strip())
                    for role in re.split(r",|\band\b|\bor\b", subject)
                ]
                actors = [_noun(role) for role in roles if re.fullmatch(r"[\w-]+(?: [\w-]+)*", role)]
            for actor in actors:
                result.extend(_clause_grants(clause, matches, actor, prohibited, handoff))
    return result


def _clause_grants(
    clause: str, matches: list[re.Match[str]], actor: str, prohibited: bool, handoff: bool
) -> list[Grant]:
    result = []
    negated = False
    polarity = []
    end = 0
    for match in matches:
        negated = negated or bool(_NEGATED.search(clause[end : match.start()]))
        polarity.append(negated)
        end = match.end()
    resource = ""
    for index in reversed(range(len(matches))):
        match = matches[index]
        end = matches[index + 1].start() if index + 1 < len(matches) else len(clause)
        stop = r"and|or|but|with|without|in|on|for|before|after|using|through|via|by|to|when|unless|once|online|that"
        if handoff:
            stop += "|while|if"
        phrase = clause[match.end() : end].partition(",")[0].strip()
        target = re.match(rf"{_DETERMINER}((?:(?!(?:{stop})\b)[\w-]+(?:\s+|$))+)", phrase)
        if target:
            resource = _noun(target[1].strip())
        if resource and match.lastgroup and polarity[index] == prohibited:
            policy = clause[match.start() : end] if handoff and prohibited else clause
            result.append(Grant(actor, match.lastgroup, resource, policy))
    return result
