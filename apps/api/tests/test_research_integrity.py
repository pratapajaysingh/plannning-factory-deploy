"""Independent examples at synthesis, ideation and package review."""

from unittest.mock import Mock

import pytest

from factory import rules, schemas, stations
from tests.test_evidence_improvements import project


def synthesize(monkeypatch, second_quote, *, feature="Report export", second_label="Download reports"):
    s = project("Readers need copies of reports.")
    products = []
    for name, label, quote in [
        ("Alpha", "Export reports", "Readers can export reports as PDF."),
        ("Beta", second_label, second_quote),
    ]:
        url = f"https://{name.lower()}.example"
        products.append(
            dict(
                name=name,
                features=[label],
                evidence_url=url,
                reachable=True,
                access="ok",
                feature_evidence={label: dict(quote=quote, url=url)},
                palette=[],
                flow=[],
                flow_basis="observed",
                complaints=[],
            )
        )
    s["research"].update(route="research", competitors=products)
    labels = {c["name"]: c["features"][0] for c in products}
    result = schemas.SynthesisOut(
        features=[],
        flow=[],
        summary="",
        table_stakes=[],
        matrix=[dict(feature=feature, products=list(labels), labels=labels)],
    )
    monkeypatch.setattr(stations, "ask", Mock(return_value=result))
    stations.s10_synthesizer(s, None)
    return s


@pytest.mark.parametrize(
    "quote",
    [
        "Editors can download reports as PDF.",
        "Readers can download reports as CSV.",
        "Readers cannot download reports as PDF.",
        "Download reports is a planned feature.",
        "Readers can download reports only to preview; saving is disabled.",
    ],
)
def test_roles_outcomes_and_affirmative_claims_must_agree(monkeypatch, quote):
    s = synthesize(monkeypatch, quote)
    assert not s["research"]["synthesis"]["table_stakes"]


def test_shared_operation_has_independent_citations(monkeypatch):
    s = synthesize(monkeypatch, "Readers can download reports as PDF.")
    assert s["research"]["synthesis"]["table_stakes"] == ["Report export"]
    assert all(c["passed"] for c in rules.package_checks(s, 0, None, 2) if c["id"] == "evidence")


@pytest.mark.parametrize("bucket", ["adopt", "improve", "differentiate"])
def test_idea_content_must_match_its_basis_at_both_reviews(monkeypatch, bucket):
    s = synthesize(monkeypatch, "Readers can download reports as PDF.")
    s["requirements"] = [stations.requirement("R1", "Copy reports", "client_confirmed")]
    s["innovation"]["needs"] = [dict(id="N1", requirement_id="R1", need="Copy reports")]
    existing = bucket == "differentiate"
    draft = schemas.IdeaDraft(
        title="Report download" if existing else "Import reports",
        description="Download the reports." if existing else "Upload reports using drag and drop.",
        research_feature="" if existing else "Report export",
        bucket=bucket,
        basis="need",
        link="N1",
        requirement_id="R1",
        job_help="Copy reports",
    )
    monkeypatch.setattr(stations, "ask", Mock(return_value=schemas.IdeateOut(ideas=[draft], design_directions=[])))
    stations.s12_ideator(s, None)
    assert not s["innovation"]["ideas"]
    s["innovation"]["ideas"] = [schemas.Idea(id="I1", status="deferred", **draft.model_dump()).model_dump()]
    assert any(not c["passed"] for c in rules.package_checks(s, 0, None, 2) if c["id"] == "evidence")


def test_independent_spans_for_unfamiliar_aliases(monkeypatch):
    s = synthesize(monkeypatch, "Readers can download reports as PDF.")
    labels = {"Alpha": "Extend loan period", "Beta": "Renew a loan"}
    feature = "Loan extension"
    for c, label, quote in zip(
        s["research"]["competitors"],
        labels.values(),
        [
            "Extend loan period online. No charge for renewals.",
            "Renew a loan before the item is due to keep it longer.",
        ],
        strict=True,
    ):
        c.update(features=[label], feature_evidence={label: dict(quote=quote, url=c["evidence_url"])})

    def ask(_, name, schema, inputs):
        if name == "synthesizer":
            return schema(
                features=[],
                flow=[],
                table_stakes=[],
                summary="",
                matrix=[dict(feature=feature, products=list(labels), labels=labels)],
            )
        assert name == "verifier" and inputs["review_stage"] == "capability"
        return schema(
            proofs=[
                dict(
                    feature=feature,
                    product=name,
                    label=label,
                    span=label,
                    action=label.split()[0],
                    resource="loan",
                    outcome=label,
                )
                for name, label in labels.items()
            ]
        )

    monkeypatch.setattr(stations, "ask", ask)
    stations.s10_synthesizer(s, None)
    syn = s["research"]["synthesis"]
    assert syn["table_stakes"] == [feature]
    assert all(c["passed"] for c in rules.package_checks(s, 0, None, 2) if c["id"] == "evidence")
    syn["shared_evidence"][feature][0]["proof"]["outcome"] = "Forged"
    assert any(not c["passed"] for c in rules.package_checks(s, 0, None, 2) if c["id"] == "evidence")
