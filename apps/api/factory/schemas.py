"""Typed contracts: agent outputs, shared-state items and API payloads."""

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Status = Literal[
    "client_confirmed", "internally_confirmed", "proposed", "assumed", "ambiguous", "missing", "conflicting",
    "market_evidence", "suggested", "approved_scope",
]  # fmt: skip
CONFIRMED: frozenset[str] = frozenset({"client_confirmed", "internally_confirmed", "approved_scope"})
REFERENCE_ONLY: frozenset[str] = frozenset({"market_evidence", "suggested"})
Release = Literal["MVP", "v2", "Future", "Cut"]
Layer = Literal["ui", "api", "data", "integration", "ops"]


class Evidence(BaseModel):
    quote: str
    source_id: str = "request"


class Requirement(BaseModel):
    id: str
    text: str
    status: Status
    category: str = "feature"
    area: str = ""
    release: Release = "MVP"
    from_gap: str | None = None
    from_idea: str | None = None
    evidence: list[Evidence] = []
    grill_ref: str | None = None
    has_authority: bool = False
    origin: str | None = None
    approval: dict[str, Any] | None = None
    note: str | None = None


class Gap(BaseModel):
    requirement_ids: list[str] = Field(default_factory=list)
    id: str
    title: str
    kind: Literal["missing", "ambiguous", "conflicting"]
    why: str
    blocking: bool = False
    impact: int = Field(3, ge=1, le=5)
    area: str = ""
    ask: str = ""
    recommend: str = ""
    resolved_by: str | None = None
    ask_client: bool = False


class Idea(BaseModel):
    id: str
    title: str
    description: str
    bucket: Literal["adopt", "improve", "differentiate", "avoid"]
    basis: Literal["need", "pain", "analogy", "hypothesis"]
    link: str = ""
    requirement_id: str = ""
    job_help: str = ""
    research_feature: str = ""
    palette: list[str] = []
    copied_from_competitor: bool = False
    value: int = 0
    effort: int = 0
    fit: int = 0
    release: Release = "MVP"
    reason: str = ""
    hero: bool = False
    status: Literal["suggested", "accepted", "deferred", "rejected", "blocked"] = "suggested"
    approval: dict[str, Any] | None = None


class Slice(BaseModel):
    id: str
    title: str
    goal: str
    layers: list[Layer]
    traces: list[str]
    depends_on: list[str] = []
    acceptance: list[str]
    excludes: list[str] = []
    mode: Literal["afk", "needs_human"] = "afk"
    tracer: bool = False

    @field_validator("acceptance", mode="before")
    @classmethod
    def validate_acceptance_scenarios(cls, value: Any) -> list[str]:
        return normalize_acceptance_scenarios(value)


_SCENARIO_PART = re.compile(r"^\s*(?P<label>given|when|then)(?::\s*|\s+)(?P<body>\S(?:.*\S)?)\s*$", re.I | re.S)
_SCENARIO_COLON_MARKER = re.compile(r"(?<![\w-])(given|when|then)(?![\w-])\s*:", re.I)
_SCENARIO_MARKER = re.compile(r"(?<![\w-])(given|when|then)(?![\w-])\s*:?", re.I)


def normalize_acceptance_scenarios(value: Any) -> list[str]:
    """Join only complete, contiguous Given/When/Then triplets."""
    if not isinstance(value, list) or not all(isinstance(item, str) and item.strip() for item in value):
        raise ValueError("acceptance must contain non-empty scenario strings")
    result: list[str] = []
    parts: list[str] = []
    expected = ("given", "when", "then")
    for item in value:
        colon_markers = list(_SCENARIO_COLON_MARKER.finditer(item))
        if len(colon_markers) == 3 and tuple(marker[1].casefold() for marker in colon_markers) == expected:
            if any(
                not item[colon_markers[index].end() : colon_markers[index + 1].start()].strip(" \t\r\n:;,.")
                for index in range(2)
            ) or not item[colon_markers[-1].end() :].strip(" \t\r\n:;,."):
                raise ValueError("each acceptance entry must have a non-empty Given, When and Then")
            if parts:
                raise ValueError("split acceptance scenarios must be contiguous Given, When, Then triplets")
            result.append(item)
            continue
        if len(colon_markers) > 1:
            raise ValueError("acceptance entries contain ambiguous Given/When/Then labels")
        markers = colon_markers or list(_SCENARIO_MARKER.finditer(item))
        if (
            len(markers) != 3
            or tuple(marker[1].casefold() for marker in markers) != expected
            or any(
                not item[markers[index].end() : markers[index + 1].start()].strip(" \t\r\n:;,.") for index in range(2)
            )
            or not item[markers[-1].end() :].strip(" \t\r\n:;,.")
        ):
            match = _SCENARIO_PART.fullmatch(item)
            if match:
                label = match["label"].casefold()
                if label != expected[len(parts)]:
                    raise ValueError("split acceptance scenarios must be contiguous Given, When, Then triplets")
                parts.append(item.strip())
                if len(parts) == len(expected):
                    result.append(" ".join(parts))
                    parts = []
                continue
            raise ValueError("each acceptance entry must be one complete Given/When/Then scenario")
        if parts:
            raise ValueError("split acceptance scenarios must be contiguous Given, When, Then triplets")
        result.append(item)
    if parts:
        raise ValueError("split acceptance scenarios must be contiguous Given, When, Then triplets")
    return result


# ---------- Agent outputs (validated structured output, one per LLM station) ----------


class IntakeOut(BaseModel):
    language: str
    project_type: Literal["website_redesign", "mobile_app", "generic"]
    category: str
    confidence: float = Field(ge=0, le=1)


class ExtractedItem(BaseModel):
    text: str
    quote: str | None = None
    category: str = "feature"


class GlossaryTerm(BaseModel):
    term: str
    definition: str
    avoid: list[str] = []


class ExtractOut(BaseModel):
    requirements: list[ExtractedItem]
    glossary: list[GlossaryTerm]


class IntakeExtractOut(IntakeOut, ExtractOut):
    """One source read for classification and verbatim extraction."""


class GapDraft(BaseModel):
    requirement_ids: list[str] = Field(default_factory=list)
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str
    kind: Literal["missing", "ambiguous", "conflicting"]
    why: str
    blocking: bool = False
    impact: int = Field(3, ge=1, le=5)
    area: str = ""
    ask: str = Field(min_length=1)
    recommend: str = Field(min_length=1)


class GapOut(BaseModel):
    gaps: list[GapDraft]


class InitialGapOut(GapOut):
    failure_quote: str | None = None

    @model_validator(mode="after")
    def check_failure_coverage(self) -> "InitialGapOut":
        if not (self.failure_quote or "").strip() and not any(g.area == "core_edge_cases" for g in self.gaps):
            raise ValueError("Include core_edge_cases with specific failures and recovery for the main action.")
        return self


class GapChoice(BaseModel):
    gap_id: str | None


class GrillQuestion(BaseModel):
    gap_id: str
    text: str
    why: str
    recommended: str
    evidence: str
    options: list[str] = []
    depends_on: list[str] = []
    unlocks: list[str] = []


class GrillOut(BaseModel):
    question: GrillQuestion | None


class IntegratedItem(BaseModel):
    qid: str
    requirement: str
    category: str = "feature"


class IntegrateOut(BaseModel):
    items: list[IntegratedItem]


class QueryOut(BaseModel):
    queries: list[str]


class RankedCompetitor(BaseModel):
    name: str
    url: str
    category: str
    one_liner: str
    job_fit_score: int = Field(ge=1, le=5)
    fit_reason: str = Field(min_length=1)


class ScoutOut(BaseModel):
    competitors: list[RankedCompetitor]


class ExplorerOut(BaseModel):
    @model_validator(mode="before")
    @classmethod
    def unwrap_properties(cls, value: Any) -> Any:
        if (
            isinstance(value, dict)
            and "properties" in value
            and set(value) <= {"properties", "type", "required", "additionalProperties"}
            and value.get("type", "object") == "object"
        ):
            return value["properties"]
        return value

    features: list[str]
    flow: list[str]
    flow_basis: Literal["observed", "inferred"]
    complaints: list[str]


class MatrixRow(BaseModel):
    labels: dict[str, str] = Field(default_factory=dict)
    feature: str
    products: list[str]


class SynthesisOut(BaseModel):
    table_stakes: list[str]
    features: list[str]
    flow: list[str]
    summary: str
    matrix: list[MatrixRow] = Field(default_factory=list)


class Need(BaseModel):
    id: str
    need: str
    job: str
    requirement_id: str = ""


class AbstractOut(BaseModel):
    needs: list[Need]
    pain_points: list[str]


class IdeaDraft(BaseModel):
    title: str
    description: str
    bucket: Literal["adopt", "improve", "differentiate", "avoid"]
    basis: Literal["need", "pain", "analogy", "hypothesis"]
    link: str = ""
    requirement_id: str = ""
    job_help: str = ""
    research_feature: str = ""
    copied_from_competitor: bool = False


class DesignDirection(BaseModel):
    name: str
    mood: str
    palette: list[Annotated[str, Field(pattern=r"^#[0-9A-Fa-f]{6}$")]]


class IdeateOut(BaseModel):
    ideas: list[IdeaDraft]
    design_directions: list[DesignDirection]
    hero_title: str = ""


class IdeaScore(BaseModel):
    idea_id: str
    value: int = Field(ge=1, le=5)
    effort: int = Field(ge=1, le=5)
    fit: int = Field(ge=1, le=5)
    release: Release
    reason: str
    helps_job: bool = True
    restates_requirement: bool


class CriticOut(BaseModel):
    scores: list[IdeaScore]


class LookAlikeOut(BaseModel):
    look_alike_ids: list[str]


class Decision(BaseModel):
    id: str
    title: str
    options: list[str] = []
    recommended: str = ""
    gap_ids: list[str] = []
    requirement_id: str | None = None


class MergeOut(BaseModel):
    decisions: list[Decision]


class Question(BaseModel):
    id: str = ""
    text: str
    why: str
    options: list[str] = []
    gap_id: str | None = None
    decision_id: str | None = None


class QuestionOut(BaseModel):
    questions: list[Question]


class WriterOut(BaseModel):
    summary: str
    goal: str
    definition_sources: dict[str, str] = Field(default_factory=dict)


class QaIssue(BaseModel):
    step: Literal[15, 16, 17]
    message: str


class CapabilityProof(BaseModel):
    feature: str
    product: str
    label: str
    span: str
    action: str
    resource: str
    outcome: str


class CapabilityReview(BaseModel):
    proofs: list[CapabilityProof]


class VerifyOut(BaseModel):
    passed: bool
    issues: list[QaIssue]


class AnswerMapping(BaseModel):
    question_id: str
    requirement: str
    resolves: bool
    category: str = "feature"


class AnswerOut(BaseModel):
    mappings: list[AnswerMapping]
    scope_changed: bool = False


class ArchiveOut(BaseModel):
    summary: str


class PrdOut(BaseModel):
    problem: str
    goals: list[str]
    non_goals: list[str]
    users: list[str]
    metrics: list[str]


class SliceOut(BaseModel):
    slices: list[Slice]


class SlicePatch(Slice):
    # Omitted fields carry no edit. Additions are validated as complete slices.
    title: str = ""
    goal: str = ""
    layers: list[Layer] = []
    traces: list[str] = []
    acceptance: list[str] = []

    @model_validator(mode="before")
    @classmethod
    def from_slice(cls, value: Any) -> Any:
        return value.model_dump(exclude_unset=True) if isinstance(value, Slice) else value


class SliceRepairOut(BaseModel):
    slices: list[SlicePatch] = []
    remove_slices: list[str] = []
    remove_acceptance: dict[str, list[str]] = {}
    remove_traces: dict[str, list[str]] = {}


class ImplementationReview(BaseModel):
    comment: str = Field(min_length=1)
    issues: list[Annotated[str, Field(min_length=1)]]
    prd_issues: list[Annotated[str, Field(min_length=1)]]


class HandoffOut(BaseModel):
    comment: str


# ---------- API payloads ----------


class UploadedFile(BaseModel):
    name: str = Field(max_length=200)
    content_base64: str


class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    client_name: str = Field("", max_length=120)
    raw_text: str = Field("", max_length=60_000)
    files: list[UploadedFile] = []


class RunCreate(BaseModel):
    research: Literal["auto", "on", "off"] = "auto"
    innovation: bool = True
    tech_review: bool = True
    llm_mode: Literal["mock", "live"] | None = None
    # Mock-only fault injection, used by tests and demos of the guards.
    inject: list[Literal["fake_quote", "clone_idea", "clone_idea_always", "horizontal_slice"]] = []


class GrillAnswer(BaseModel):
    qid: str
    action: Literal["answer", "dont_know", "ask_client", "skip", "stop"]
    answer: str | None = Field(None, max_length=4000)
    has_authority: bool = False


class ClientAnswer(BaseModel):
    question_id: str
    answer: str = Field("", max_length=4000)


class IdeaDecision(BaseModel):
    idea_id: str
    decision: Literal["accept", "defer", "reject"]


class ClientAnswers(BaseModel):
    round: int = Field(ge=1)
    respondent: str = Field("Client", max_length=120)
    answers: list[ClientAnswer]
    idea_decisions: list[IdeaDecision] = []
    scope_changed: bool = False


class GatePayload(BaseModel):
    """Validated further per gate in gates.py."""

    model_config = ConfigDict(extra="allow")
    action: str


class ExportRequest(BaseModel):
    format: Literal["md", "json", "csv"]
    what: Literal["prd", "brief", "slices", "state"] | None = None
