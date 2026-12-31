import io
import json
import runpy
import socket
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from pydantic import ValidationError

from factory import diagnostics, gates, llm, schemas, stations
from factory.providers import TavilySearch
from factory.settings import get_settings
from factory.state import new_state


def state():
    return new_state(
        "Web app", "Client", [{"id": "request", "text": "Editors compare drafts and publish changes"}], {}, "live"
    )


@pytest.mark.parametrize("fenced", [True, False])
@pytest.mark.parametrize("wrapper", [{}, {"type": "object", "required": ["features"]}])
def test_first_attempt_explorer(monkeypatch, fenced, wrapper):
    monkeypatch.setattr(type(get_settings()), "model_for", lambda *_: "test/model")
    data = dict(features=["Compare drafts"], flow=[], flow_basis="inferred", complaints=[])
    text = json.dumps({**wrapper, "properties": data})
    response = Mock(return_value="\x60\x60\x60json\n" + text + "\n\x60\x60\x60" if fenced else text)
    monkeypatch.setattr(llm, "_complete", response)
    assert llm.ask(state(), "explorer", schemas.ExplorerOut, {}).model_dump() == data
    response.assert_called_once()


def test_invalid_wrapper_is_not_evidence(monkeypatch):
    monkeypatch.setattr(type(get_settings()), "model_for", lambda *_: "test/model")
    bad = {"properties": {"features": {"type": "array"}, "flow_basis": "guess"}}
    with pytest.raises(ValidationError):
        schemas.ExplorerOut.model_validate(bad)
    provider = Mock(return_value=json.dumps(bad))
    monkeypatch.setattr(llm, "_complete", provider)
    with pytest.raises(llm.RecoverableError, match="invalid data twice"):
        llm.ask(state(), "explorer", schemas.ExplorerOut, {})
    assert provider.call_count == 2


def test_transient_then_unknown_price(monkeypatch):
    reply = SimpleNamespace(
        usage=SimpleNamespace(total_tokens=9), choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))]
    )
    model = Mock(side_effect=[httpx.ReadTimeout("private"), reply])
    monkeypatch.setitem(
        sys.modules, "litellm", SimpleNamespace(completion=model, completion_cost=Mock(side_effect=ValueError))
    )
    monkeypatch.setattr(llm.time, "sleep", Mock())
    usage = state()["meta"]["usage"]
    assert llm._complete("model", [], usage) == "{}"
    assert usage["tokens"] == 9 and usage["unpriced_calls"] == 1
    assert model.call_count == 2 and model.call_args.kwargs["num_retries"] == 0
    assert model.call_args.kwargs["timeout"].connect == 10


def test_http_authentication_is_fatal_and_safe(monkeypatch, caplog):
    exc = httpx.HTTPStatusError(
        "private", request=httpx.Request("GET", "https://example.com"), response=httpx.Response(401)
    )
    model = Mock(side_effect=exc)
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=model))
    with (
        caplog.at_level("INFO", logger="factory.progress"),
        pytest.raises(llm.AgentError, match="authentication HTTP 401") as err,
    ):
        llm._complete("model", [], state()["meta"]["usage"])
    assert not isinstance(err.value, llm.RecoverableError)
    model.assert_called_once()
    assert "private" not in str([r.progress for r in caplog.records if hasattr(r, "progress")])
    assert diagnostics.classify(socket.gaierror(-3, "private")) == ("dns", None)


def test_search_errors_do_not_become_empty_results(monkeypatch):
    response = httpx.Response(403, request=httpx.Request("POST", "https://example.com"))
    from contextlib import nullcontext

    client = Mock()
    client.post.return_value = response
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: nullcontext(client))
    with pytest.raises(llm.AgentError, match="forbidden HTTP 403"):
        TavilySearch("test").search(["compare drafts"])


def test_parallel_partial_failure_retains_usage_and_excludes_unreviewed(drive, monkeypatch):
    d = drive()
    d.until("gate1")
    products = d.payload()["candidates"]
    original = stations.explore_one

    def partial(s, c):
        if c["url"] == products[0]["url"]:
            s["meta"]["usage"].update(tokens=17, unpriced_calls=1)
            raise llm.RecoverableError("explorer failed schema validation twice")
        return original(s, c)

    monkeypatch.setattr(stations, "explore_one", partial)
    d.step("gate1")
    d.until("gate2")
    s = d.state
    result = s["research"]["competitors"]
    assert [c["url"] for c in result] == [p["url"] for p in products]
    assert result[0]["error"] and not result[0]["features"]
    assert result[0]["fit_reason"] == products[0]["fit_reason"]
    assert "not reviewed" in s["brief"]["markdown"]
    assert s["meta"]["usage"]["tokens"] == 17 and s["meta"]["usage"]["unpriced_calls"] == 1
    assert s["research"]["synthesis"]


def test_all_unavailable_no_synthesis(monkeypatch):
    s = state()
    s["research"]["competitors"] = [{"access": "blocked", "name": "unread"}]
    monkeypatch.setattr(stations, "ask", Mock(side_effect=AssertionError))
    assert "could be reviewed" in stations.s10_synthesizer(s, None)
    assert not s["research"]["synthesis"]


def test_gate_preserves_original_fit_only():
    s = state()
    product = dict(name="Paper", url="https://example.com")
    s["research"]["candidates"] = [{**product, "fit_reason": "Shows differences", "job_fit_score": 4}]
    data = gates.validate("gate1", {"competitors": [{**product, "fit_reason": "invented"}]}, s)
    assert data["competitors"][0]["fit_reason"] == "Shows differences"


def test_live_no_administrative_padding(monkeypatch):
    s = state()
    monkeypatch.setattr(stations, "ask", Mock(side_effect=AssertionError))
    stations.s15_merger(s, None)
    stations.s16_question_strategist(s, None)
    assert s["questions"] == []


def test_prioritize_main_job_over_secondary_rule(monkeypatch):
    s = state()
    monkeypatch.setattr(
        stations,
        "ask",
        Mock(return_value=schemas.QueryOut(queries=["publish changes", "editors compare drafts and publish changes"])),
    )
    stations.s7_sanitizer(s, None)
    assert s["research"]["queries"][0].startswith("editors compare drafts")


def test_diagnostics_redact_and_do_not_claim_zero(monkeypatch, tmp_path):
    module = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts/verify_live.py"))
    monkeypatch.setitem(module["save"].__globals__, "DEST", tmp_path)
    monkeypatch.setenv("TEST_API_KEY", "private-value")
    stream = io.StringIO()
    progress = module["Progress"]("test", "private-value", stream)
    progress.record("llm.response", tokens=8, cost_usd=None)
    progress.record("llm.response", tokens=2, cost_usd=0.2)
    text = (tmp_path / "test.json").read_text()
    assert "private-value" not in text + stream.getvalue()
    assert json.loads(text)["usage"] == {"tokens": 10, "cost_usd": None}
    assert not module["verified"]({"qa": {"passed": True}})


def test_connection_error_does_not_report_synthetic_http_500():
    class APIConnectionError(Exception):
        status_code = 500

    error = APIConnectionError()
    assert diagnostics.classify(error) == ("connection", None)
    error.__cause__ = socket.gaierror(-3, "private")
    assert diagnostics.classify(error) == ("dns", None)


def test_empty_capture_never_prompts_explorer(monkeypatch):
    browser = Mock()
    browser.capture.return_value = dict(access="ok", reachable=True, palette=[], text="  ")
    monkeypatch.setattr(stations, "browser_provider", lambda *_: browser)
    monkeypatch.setattr(stations, "ask", Mock(side_effect=AssertionError))
    data = stations.explore_one(state(), dict(name="Empty", url="https://example.com"))
    assert data["access"] == "blocked" and data["error"] == "No readable content"


def test_no_unprompted_budget_or_duplicate_gap(monkeypatch):
    s = state()
    data = dict(
        kind="missing", title="Issue", why="Reason", ask="What if publishing fails?", recommend="Keep the draft."
    )
    edge = schemas.GapDraft(**data, area="core_edge_cases")
    budget = schemas.GapDraft(**data, area="budget")
    monkeypatch.setattr(stations, "ask", Mock(return_value=schemas.InitialGapOut(gaps=[budget, edge, edge])))
    stations.s3_gap_analyst(s, None)
    assert [g["area"] for g in s["gaps"]] == ["core_edge_cases"]


def test_qa_cannot_pass_with_unresolved_issues(monkeypatch):
    s = state()
    out = schemas.VerifyOut(passed=True, issues=[schemas.QaIssue(step=17, message="Unsupported claim")])
    monkeypatch.setattr(stations, "ask", Mock(return_value=out))
    stations.s19_verifier(s, None)
    assert not s["qa"]["passed"] and s["qa"]["next"] == 17


def test_verification_walks_real_gates_with_mock_providers(client, monkeypatch, tmp_path):
    module = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts/verify_live.py"))
    monkeypatch.setitem(module["save"].__globals__, "DEST", tmp_path)

    class Offline:
        get = client.get

        def post(self, path, json):
            if path.endswith("/runs"):
                json["llm_mode"] = "mock"
            return client.post(path, json=json)

    progress = module["Progress"](
        "offline", "We need an app like Uber for dog groomers. Launch soon. Not too expensive.", io.StringIO()
    )
    progress.result["mode"] = "mock"
    assert module["run"](Offline(), progress) == "completed", progress.result.get("failure")
    assert progress.result["qa"]["passed"]
    assert progress.result["prd"] and progress.result["slices"]
    assert progress.result["client_rounds"]
    assert progress.result["research"]["synthesis"]
    progress.result["qa"]["brief_override"] = True
    assert not module["verified"](progress.result)


@pytest.mark.parametrize("text", ["Editors compare drafts", ""])
def test_vision_503_keeps_independent_evidence_only(monkeypatch, text):
    s = state()
    monkeypatch.setattr(type(get_settings()), "model_for", lambda *_: "nvidia_nim/test")
    browser = Mock()
    browser.capture.return_value = dict(access="ok", reachable=True, palette=[], text=text, _image="test-image")
    monkeypatch.setattr(stations, "browser_provider", lambda *_: browser)
    monkeypatch.setattr(stations, "_review_snippets", lambda *_: ["A review"])
    error = httpx.HTTPStatusError(
        "private", request=httpx.Request("POST", "https://example.com"), response=httpx.Response(503)
    )
    payload = dict(features=["Compare drafts"], flow=[], flow_basis="inferred", complaints=[])
    reply = SimpleNamespace(
        usage=SimpleNamespace(total_tokens=25),
        choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))],
    )
    calls = Mock(side_effect=[error, error, error, reply])
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=calls, completion_cost=lambda _: None))
    monkeypatch.setattr(llm.time, "sleep", Mock())
    product = dict(name="Editor", url="https://example.com")
    if not text:
        with pytest.raises(llm.ServiceUnavailable):
            stations.explore_one(s, product)
        assert calls.call_count == 3
        return
    result = stations.explore_one(s, product)
    assert result["review_basis"] == "page_text" and result["vision_error"] == "HTTP 503"
    assert result["features"] == payload["features"] and s["meta"]["usage"]["tokens"] == 25
    assert calls.call_count == 4
    first, second, third, last = [c.kwargs for c in calls.call_args_list]
    assert "response_format" in first and "response_format" not in second
    assert first["messages"] == second["messages"] == third["messages"]
    body = last["messages"][1]["content"]
    assert text in body and "A review" in body and "test-image" not in body


def test_verification_identifies_only_failed_comparison():
    module = runpy.run_path(str(Path(__file__).resolve().parents[3] / "scripts/verify_live.py"))
    checks = [{"passed": True}]
    data = dict(
        qa=dict(passed=True, checks=checks, handoff=checks),
        brief="b",
        prd="p",
        baseline={"id": 1},
        queries=["compare"],
        slices=["s"],
        competitors=["Editor"],
        research=dict(route="research", competitors=[{"error": "Model server HTTP 503"}]),
    )
    assert module["verification_issues"](data) == ["No synthesis for 1 selected products. Model server HTTP 503"]


def test_short_alias_inside_preferred_term_is_not_a_violation():
    from factory.rules import glossary_violations

    terms = [{"term": "monthly attendance percentage", "avoid": ["monthly attendance", "attendance percentage"]}]
    assert not glossary_violations("Monthly attendance percentage. MONTHLY  ATTENDANCE percentage!", terms)
    assert glossary_violations("Monthly attendance percentage and monthly attendance.", terms) == ["monthly attendance"]
    assert glossary_violations("Attendance percentage for one class.", terms) == ["attendance percentage"]


def test_writer_uses_confirmed_definition_and_keeps_alias_check(monkeypatch):
    s = state()
    s["glossary"] = [dict(term="completion ratio", definition="Count all tasks.", avoid=["completion"])]
    rule = "Completion ratio equals completed tasks divided by assigned tasks."
    s["requirements"] = [stations.requirement("R1", rule, "internally_confirmed", area="core_processing")]
    writer = Mock(return_value=schemas.WriterOut(summary="Show completion ratio.", goal="Measure completion ratio."))
    monkeypatch.setattr(stations, "ask", writer)
    stations.s17_writer(s, None)
    assert rule in s["brief"]["markdown"].split("## Glossary")[-1]
    assert s["glossary"][0]["avoid"] == ["completion"]
    stations.s18_checker(s, None)
    assert next(c for c in s["qa"]["checks"] if c["id"] == "glossary")["passed"]


def test_writer_definition_reference_cannot_promote_assumptions_or_unknown_sources():
    s = state()
    s["glossary"] = [dict(term="task rate", definition="Original", avoid=[])]
    s["requirements"] = [
        stations.requirement("R1", "Divide tasks by time to get task rate.", "assumed", area="core_processing")
    ]
    for rid in ["R1", "R404"]:
        stations._align_definitions(s, {"task rate": rid})
        assert s["glossary"][0]["definition"] == "Original"
    s["requirements"][0]["status"] = "client_confirmed"
    stations._align_definitions(s, {"task rate": "R1"})
    assert s["glossary"][0]["definition"] == s["requirements"][0]["text"]


def test_missing_proxy_dependency_is_not_a_server_failure():
    class ProviderError(Exception):
        status_code = 500

    error = ProviderError()
    error.__cause__ = ImportError("SOCKS proxy needs socksio")
    assert diagnostics.classify(error) == ("missing_socksio", None)


@pytest.mark.parametrize("gate", ["gate2", "gate4"])
def test_judge_rejects_override_before_approval(gate, monkeypatch):
    monkeypatch.setattr(get_settings(), "judge_mode", True)
    with pytest.raises(gates.GateError, match="Overrides"):
        gates.validate(gate, {"action": "approve", "override": True}, state())


def test_checkpoint_manifest_change_fails_before_provider(monkeypatch):
    old = state()
    old["meta"]["manifest"] = "previous"
    provider = Mock()
    monkeypatch.setattr(llm, "_complete", provider)
    with pytest.raises(llm.AgentError, match="pinned build"):
        llm.ask(old, "explorer", schemas.ExplorerOut, {})
    provider.assert_not_called()


@pytest.mark.parametrize("missing", [True, False])
def test_browser_unavailable_uses_guarded_http(monkeypatch, tmp_path, missing):
    from factory import providers

    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    if not missing:
        driver = Mock()
        driver.return_value.__enter__ = Mock(return_value=driver)
        driver.return_value.__exit__ = Mock(return_value=False)
        driver.chromium.launch.side_effect = RuntimeError("browser unavailable")
        module = SimpleNamespace(sync_playwright=driver, Error=RuntimeError, Route=Mock)
        monkeypatch.setitem(sys.modules, "playwright.sync_api", module)
    guard = Mock(side_effect=[False] if missing else [True, False])
    monkeypatch.setattr(providers, "guard", guard)
    page = providers.PlaywrightBrowser(tmp_path).capture("https://example.com", {"example.com"})
    assert page == providers.BLOCKED
    assert guard.call_count == (1 if missing else 2)


def test_parallel_failure_emits_once_and_retries_from_explorer(drive, monkeypatch):
    d = drive()
    d.until("gate1")
    with monkeypatch.context() as m:
        m.setattr(stations, "explore_one", Mock(side_effect=ValueError("private detail")))
        d.step("gate1")
        assert d.wait() == "failed"
    failures = [e for e in d.events if e["type"] == "station.failed"]
    assert [(e["station"], e["error"]) for e in failures] == [(9, "ValueError")]
    assert d.c.post(f"/api/runs/{d.rid}/retry").status_code == 202
    d.until("gate2")
    assert sum(e["type"] == "station.started" and e["station"] == 9 for e in d.events) == 1




def test_synthesis_groups_repeated_lines_without_losing_evidence(monkeypatch):
    from copy import deepcopy

    s = state()
    line = "Export reports and compare drafts. " + "More details. " * 300
    labels = ["Export reports", "Compare drafts"]
    products = [
        dict(
            name=name,
            features=labels,
            flow=[],
            flow_basis="observed",
            complaints=[],
            feature_evidence={label: dict(quote=line, url=f"https://{name}.example") for label in labels},
            evidence_url=f"https://{name}.example",
        )
        for name in ("alpha", "beta")
    ]
    s["research"]["competitors"] = products
    original = deepcopy(products)
    ask = Mock(return_value=schemas.SynthesisOut(features=[], flow=[], summary="", table_stakes=[]))
    monkeypatch.setattr(stations, "ask", ask)
    stations.s10_synthesizer(s, None)
    payload = ask.call_args.args[3]["competitors"]
    assert json.dumps(payload).count(line) == len(products)
    assert [p["name"] for p in payload] == ["alpha", "beta"]
    for product in payload:
        assert product["quotes"] == [{"quote": line, "labels": labels}]
    assert products == original
    assert s["research"]["synthesis"]["features"] == labels


def test_synthesis_timeout_reports_cause_without_retrying_or_leaking_inputs(monkeypatch):
    monkeypatch.setattr(type(get_settings()), "model_for", lambda *_: "nvidia_nim/test")
    clock = SimpleNamespace(now=0.0, sleep=Mock())
    clock.monotonic = lambda: clock.now
    monkeypatch.setattr(llm, "time", clock)

    def timeout(**kwargs):
        clock.now += kwargs["timeout"].read
        raise httpx.ReadTimeout("private provider detail")

    provider = Mock(side_effect=timeout)
    monkeypatch.setitem(sys.modules, "litellm", SimpleNamespace(completion=provider))
    logger = Mock()
    monkeypatch.setattr(llm.structlog, "get_logger", lambda: logger)
    progress = Mock()
    monkeypatch.setattr(llm, "report", progress)
    s = state()
    s["meta"]["efficient"] = True
    with pytest.raises(llm.GenerationDeadline):
        llm.ask(s, "synthesizer", schemas.SynthesisOut, {"competitors": ["private evidence"]})
    provider.assert_called_once()
    clock.sleep.assert_not_called()
    progress.assert_any_call("llm.error", category="timeout", status=None, retry=False, provider_s=120)
    fields = logger.warning.call_args.kwargs
    assert fields["agent"] == "synthesizer" and fields["category"] == "timeout"
    assert fields["generation"] == 1 and fields["elapsed_s"] == 120
    assert fields["data_chars"] > 0 and "private" not in str(logger.warning.call_args)


def test_failed_synthesis_resumes_from_explorer_checkpoint(monkeypatch):
    from langgraph.checkpoint.sqlite import SqliteSaver

    from factory import graph

    s = state()
    s["meta"]["options"]["innovation"] = True
    s["research"]["competitors"] = [
        dict(name="Alpha", features=["Compare drafts"], flow=[], flow_basis="observed", complaints=[])
    ]
    ask = Mock(
        side_effect=[llm.GenerationDeadline(), schemas.SynthesisOut(features=[], flow=[], summary="", table_stakes=[])]
    )
    monkeypatch.setattr(stations, "ask", ask)
    monkeypatch.setattr(graph, "_begin", Mock(return_value=0))
    monkeypatch.setattr(graph, "_finish", Mock())
    monkeypatch.setattr(graph, "trace", SimpleNamespace(get=lambda: {"visit": "test"}))
    config = {"configurable": {"thread_id": "resume-synthesis"}}
    with SqliteSaver.from_conn_string(":memory:") as saver:
        workflow = graph.build_graph(saver)
        workflow.update_state(config, {"s": s, "explored": []}, as_node="explore_join")
        with pytest.raises(graph.StationFailure) as error:
            workflow.invoke(None, config, interrupt_before=["n11"])
        assert error.value.station == 10 and workflow.get_state(config).next == ("n10",)
        workflow.invoke(None, config, interrupt_before=["n11"])
        assert workflow.get_state(config).next == ("n11",)
        assert [call.args[1] for call in ask.call_args_list] == ["synthesizer", "synthesizer"]

