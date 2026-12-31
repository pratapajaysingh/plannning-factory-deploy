"""Offline regressions for the issue register. Providers are stubbed at their edges."""

import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest

from factory import gates, graph, providers, rules, schemas, stations
from factory.llm import AgentError
from factory.state import new_state


def project(text="Editors route annotated manuscripts to accessible review queues."):
    return new_state(
        "Workflow",
        "Client",
        [{"id": "request", "name": "Request", "text": text}],
        {"innovation": True},
        "live",
    )


def search_response(status, **data):
    request = httpx.Request("POST", "https://example.org")
    return httpx.Response(status, request=request, json=data)


@pytest.mark.parametrize("denied_after_success", [False, True])
def test_discovery_keeps_independent_source_pages_and_partial_provider_results(monkeypatch, denied_after_success):
    example_pages = [
        {"url": "https://examples.org/publish", "title": "Publishing", "content": "Publish manuscripts"},
        {"url": "https://examples.org/annotations", "title": "Editorial reviews", "content": "Route annotations"},
    ]
    http = Mock()
    success = search_response(200, results=[*example_pages, example_pages[0]])
    if denied_after_success:
        http.post.side_effect = [success, search_response(403)]
        error = "Search forbidden HTTP 403"
    else:
        http.post.side_effect = [search_response(503), search_response(503), success]
        error = "Search server HTTP 503"
    monkeypatch.setattr(providers.httpx, "Client", lambda **_: nullcontext(http))
    monkeypatch.setattr(providers.time, "sleep", Mock())
    monkeypatch.setattr(stations, "search_provider", lambda _: providers.TavilySearch("test"))
    s = project()
    s["research"]["queries"] = ["workflow examples", "manuscript annotation review"]

    def score(_, __, schema, inputs):
        assert [r["url"] for r in inputs["results"]] == [r["url"] for r in example_pages]
        return schema(
            competitors=[
                dict(
                    name="Wrong model label",
                    url=example_pages[1]["url"],
                    category="",
                    one_liner="Routes annotations",
                    job_fit_score=5,
                    fit_reason="Demonstrates routing annotations",
                ),
                dict(
                    name="Unverified URL",
                    url="https://unknown.org/",
                    category="",
                    one_liner="Unknown",
                    job_fit_score=5,
                    fit_reason="Claim",
                ),
            ]
        )

    monkeypatch.setattr(stations, "ask", score)
    assert "Some queries failed" in stations.s8_scout(s, None)
    assert s["research"]["discovery"] == {
        "status": "partial",
        "result_count": 2,
        "candidate_count": 1,
        "errors": [error],
    }
    candidate = s["research"]["candidates"][0]
    assert candidate["name"] == "Editorial reviews"
    selected = gates.validate(
        "gate1",
        {
            "competitors": [
                candidate,
                {"name": "Manual label", "url": "https://other.org/review"},
            ]
        },
        s,
    )["competitors"]
    assert [c["selection_source"] for c in selected] == ["search", "manual"]
    assert selected[0]["discovery_title"] == "Editorial reviews"


@pytest.mark.parametrize("outcome", ["empty", "filtered", "error"])
def test_discovery_outcomes_are_distinct(monkeypatch, outcome):
    s = project("Operators match lab samples to processing instruments.")
    s["research"]["queries"] = ["laboratory sample processing"]
    row = {"name": "Publication", "url": "https://example.org", "snippet": "Academic index"}
    search = Mock(return_value=[] if outcome == "empty" else [row])
    if outcome == "error":
        search.side_effect = AgentError("Search authentication HTTP 401")
    monkeypatch.setattr(stations, "search_provider", lambda _: SimpleNamespace(search=search))
    ask = Mock(return_value=schemas.ScoutOut(competitors=[]))
    monkeypatch.setattr(stations, "ask", ask)
    if outcome == "error":
        with pytest.raises(AgentError, match="HTTP 401"):
            stations.s8_scout(s, None)
        ask.assert_not_called()
        return
    stations.s8_scout(s, None)
    assert s["research"]["discovery"]["status"] == outcome
    assert s["research"]["candidates"] == []
    assert ask.call_count == (1 if outcome == "filtered" else 0)


def test_http_capture_distinguishes_robots_http_status_and_unapproved_redirect(monkeypatch):
    url = "https://example.org/start"
    request = httpx.Request("GET", url)
    monkeypatch.setattr(providers, "_address_problem", lambda _: None)
    robots = Mock(return_value=httpx.Response(200, text="User-agent: *\nDisallow: /start"))
    monkeypatch.setattr(providers.httpx, "get", robots)
    stream = Mock()
    monkeypatch.setattr(providers.httpx, "stream", stream)
    assert "Robots policy disallows" in providers.HttpBrowser().capture(url, {"example.org"})["error"]
    stream.assert_not_called()

    robots.return_value = httpx.Response(404)
    stream.return_value = nullcontext(httpx.Response(403, request=request))
    assert "HTTP 403" in providers.HttpBrowser().capture(url, {"example.org"})["error"]

    stream.reset_mock()
    stream.return_value = nullcontext(
        httpx.Response(
            302,
            request=request,
            headers={"Location": "https://different.org/target"},
        )
    )
    assert "unapproved host" in providers.HttpBrowser().capture(url, {"example.org"})["error"]
    stream.assert_called_once()


@pytest.mark.parametrize("mode", ["slow", "permanent", "text", "blocked", "interstitial", "unstable"])
def test_visual_capture_waits_for_content_and_omits_unusable_images(monkeypatch, tmp_path, mode):
    browser = Mock()
    page = browser.new_page.return_value
    page.url = "https://example.org/inspections"
    page.goto.return_value = SimpleNamespace(status=403 if mode == "blocked" else 200)
    playwright = Mock()
    playwright.chromium.launch.return_value = browser
    monkeypatch.setitem(
        sys.modules,
        "playwright.sync_api",
        SimpleNamespace(
            Error=RuntimeError,
            Route=Mock,
            sync_playwright=lambda: nullcontext(playwright),
        ),
    )
    monkeypatch.setattr(providers, "guard", lambda *_: True)
    monkeypatch.setattr(providers, "get_thresholds", lambda: {"browser": {"max_seconds": 15, "max_steps": 6}})
    shell = dict(ready=False, text="", signature="", interstitial=mode == "interstitial")
    main = dict(
        ready=True,
        text="Inspect rail equipment and report defects.",
        signature="inspections",
        interstitial=False,
        title="Inspections",
    )
    if mode == "text":
        shell.update(text=main["text"], title=main["title"])
    samples = iter([shell, main, main, main, shell if mode == "unstable" else main])

    def evaluate(script):
        if script == providers._CSS_COLORS:
            return ["#316771"]
        return next(samples) if mode in ("slow", "unstable") else shell

    page.evaluate.side_effect = evaluate
    page.screenshot.return_value = b"fixture screenshot payload"
    result = providers.PlaywrightBrowser(tmp_path).capture(page.url, {"example.org"})
    if mode == "slow":
        assert page.wait_for_timeout.call_count == 3
        assert result["capture_status"] == "rendered" and result["palette"] == ["#316771"]
        assert (tmp_path / result["screenshot"]).exists()
    else:
        assert not list(tmp_path.iterdir())
        assert "screenshot" not in result and result["palette"] == []
        if mode in ("text", "unstable"):
            assert result["capture_status"] == "incomplete" and result["text"] == main["text"]
            assert result["access"] == "ok"
        else:
            assert result["access"] == "blocked"
        if mode == "blocked":
            page.evaluate.assert_not_called()


def test_explorer_keeps_text_only_review_when_capture_is_incomplete(monkeypatch):
    s = project("Inspect rail equipment and report defects.")
    capture = providers.PlaywrightBrowser._incomplete(
        "Inspect rail equipment and report defects.", "https://example.org/inspections", "Rail inspections"
    )
    monkeypatch.setattr(stations, "browser_provider", lambda *_: SimpleNamespace(capture=lambda *_: capture))
    ask = Mock(
        return_value=schemas.ExplorerOut(
            features=["report defects", "automatic scheduling"],
            flow=[],
            flow_basis="inferred",
            complaints=[],
        )
    )
    monkeypatch.setattr(stations, "ask", ask)
    result = stations.explore_one(s, {"name": "Inspections", "url": "https://example.org/inspections"})
    assert result["review_basis"] == "page_text"
    assert result["features"] == ["report defects"]
    assert result["capture_status"] == "incomplete"
    assert not result["screenshot"] and not result["palette"]
    assert ask.call_args.args[-1]["_image"] is None


def test_ideas_ground_applicable_categories_and_preserve_decisions(monkeypatch):
    s = project("Lab coordinators schedule calibration for shared instruments.")
    r = stations.requirement("R1", "Schedule calibration for shared instruments", "client_confirmed")
    s["requirements"] = [r]
    inn = s["innovation"]
    inn["needs"] = [{"id": "N1", "requirement_id": "R1", "need": "Plan instrument downtime"}]
    inn["ideas"] = [
        schemas.Idea(
            id="I8",
            title="Old idea",
            description="Rejected after review",
            bucket="differentiate",
            basis="hypothesis",
            status="rejected",
        ).model_dump()
    ]
    s["research"]["competitors"] = [
        {
            "name": "Lab A",
            "access": "ok",
            "features": ["Service calendar", "Due date alerts"],
            "complaints": ["Duplicate notifications interrupt work"],
            "palette": [],
        },
        {"name": "Lab B", "access": "ok", "features": ["Due date alerts"], "complaints": [], "palette": []},
        {"name": "Failed review", "access": "blocked", "features": ["Vendor chat"], "palette": []},
    ]
    s["research"]["synthesis"] = {"table_stakes": ["Due date alerts"]}
    common = dict(requirement_id="R1", job_help="Keeps the instruments available for scheduled work")

    def propose(_, __, schema, inputs):
        assert inputs["observed_features"] == ["Due date alerts", "Service calendar"]
        return schema(
            ideas=[
                dict(
                    title="Grouped due alerts",
                    description="Group due notices by instrument",
                    bucket="adopt",
                    research_feature="Due date alerts",
                    basis="need",
                    link="N1",
                    **common,
                ),
                dict(
                    title="Downtime preview",
                    description="Show service conflict before booking",
                    bucket="improve",
                    research_feature="Service calendar",
                    basis="need",
                    link="N1",
                    **common,
                ),
                dict(
                    title="Avoid duplicate notices",
                    description="Avoid sending the same notice twice",
                    bucket="avoid",
                    basis="pain",
                    link="Duplicate notifications interrupt work",
                    **common,
                ),
                dict(
                    title="Add chat",
                    description="Chat with the vendor",
                    bucket="improve",
                    research_feature="Vendor chat",
                    basis="need",
                    link="N1",
                    **common,
                ),
            ],
            design_directions=[dict(name="Cool", mood="Quiet", palette=["#123456"] * 4)],
        )

    monkeypatch.setattr(stations, "ask", propose)
    stations.s12_ideator(s, None)
    assert [i["id"] for i in inn["ideas"]] == ["I8", "I9", "I10", "I11"]
    assert {i["bucket"] for i in inn["ideas"][1:]} == {"adopt", "improve", "avoid"}
    assert inn["design_directions"][0]["palette"] == ["#123456"] * 4
    assert rules.idea_summary(s)["pending"] == 2
    for idea in rules.pending_ideas(s):
        idea.update(status="rejected")
    assert rules.idea_summary(s)["status"] == "evaluated"
    assert rules.idea_summary(s)["generated"] == 4
    assert rules.idea_summary(s)["pending"] == 0


@pytest.mark.parametrize("decisions", [0, 1, 9])
def test_question_count_follows_open_decisions_in_both_paths(monkeypatch, decisions):
    s = project("Manage handoffs and audit evidence for transit dispatch.")
    tasks = [
        "assign dispatch roles",
        "accept trip assignments",
        "transfer cases",
        "record departure",
        "log equipment faults",
        "restore missing records",
        "notify operators",
        "audit edits",
        "retry failed imports",
    ]
    s["gaps"] = [
        schemas.Gap(
            id=f"G{n}",
            title=text,
            why="Independent operating rule",
            kind="missing",
            blocking=True,
            ask=f"Who should {text}?",
            recommend=f"The duty supervisor should {text}.",
        ).model_dump()
        for n, text in enumerate(tasks[:decisions], 1)
    ]
    s["decisions"] = [
        schemas.Decision(id=f"D{n}", title=g["title"], gap_ids=[g["id"]]).model_dump()
        for n, g in enumerate(s["gaps"], 1)
    ]
    ask = Mock(return_value=schemas.QuestionOut(questions=[]))
    monkeypatch.setattr(stations, "ask", ask)

    for efficient in (False, True):
        s["meta"]["efficient"] = efficient
        stations.s16_question_strategist(s, None)
        assert len(s["questions"]) == decisions
        assert rules.question_problems(s["questions"], s, 0, None) == []
        if decisions:
            assert rules.question_problems(s["questions"][:-1], s, 0, None)
    assert ask.call_count == (1 if decisions else 0)


def test_followups_continue_on_progress_and_stop_with_unresolved_blockers():
    s = project("Publish incident updates across region boundaries.")
    s["gaps"] = [
        schemas.Gap(id=f"G{n}", title=f"Region {n}", kind="missing", why="Routing coverage", blocking=True).model_dump()
        for n in range(1, 4)
    ]
    questions = [{"gap_id": g["id"]} for g in s["gaps"]]
    s["client_rounds"].append({"questions": questions, "settled_count": 0})
    assert graph.after_archivist({"s": s}) == "n3"
    for i in (0, 1):
        s["gaps"][i]["resolved_by"] = f"R{i}"
        s["client_rounds"].append({"questions": questions[i:], "settled_count": 1})
        assert graph.after_archivist({"s": s}) == "n3"
    s["client_rounds"].append({"questions": questions[2:], "settled_count": 0})
    assert graph.after_archivist({"s": s}) == "gate3_open"
    assert [g["id"] for g in rules.blocking_gaps(s)] == ["G3"]


def test_brief_download_appends_record_and_only_includes_generated_backlog(drive):
    d = drive()
    d.until("gate2")
    url = f"/api/projects/{d.pid}/export"
    result = d.c.post(url, json={"format": "md", "what": "brief"})
    assert result.status_code == 200
    assert result.text.startswith(d.state["brief"]["markdown"].rstrip())
    assert "No backlog has been generated." in result.text
    assert "## S0:" not in result.text
    assert d.c.post(url, json={"format": "csv"}).status_code == 409
    assert d.c.post(url, json={"format": "json", "what": "slices"}).status_code == 409

    d.until("completed")
    result = d.c.post(url, json={"format": "md", "what": "brief"})
    assert result.status_code == 200
    for part in (
        "Approved scope",
        "Requirement evidence and approvals",
        "GRILL".title(),
        "Client interview round 1",
        "Research evidence and coverage",
        "Search query:",
        "Selected address:",
        "Feature comparison",
        "Idea evaluations and decisions",
        "accepted",
        "deferred",
        "Design directions",
        "Originality checks",
        "Station telemetry",
        "Run history",
        "Handoff readiness",
        "## S0:",
        "Acceptance criteria",
    ):
        assert part in result.text, part
    first = d.state["client_rounds"][0]["answers"][0]["answer"]
    assert f"> {first}" in result.text
    assert d.state["idea_summary"]["status"] == "evaluated"


@pytest.mark.parametrize("shared_host", [True, False])
def test_browser_redirect_requires_approved_host(monkeypatch, tmp_path, shared_host):
    start = "https://example.org/start"
    target = f"https://{'example' if shared_host else 'outside'}.org/review"
    browser = Mock()
    page = browser.new_page.return_value
    playwright = Mock()
    playwright.chromium.launch.return_value = browser
    monkeypatch.setitem(
        sys.modules,
        "playwright.sync_api",
        SimpleNamespace(
            Error=RuntimeError,
            Route=Mock,
            sync_playwright=lambda: nullcontext(playwright),
        ),
    )
    monkeypatch.setattr(providers, "_address_problem", lambda _: None)
    monkeypatch.setattr(providers, "is_public_url", lambda _: True)
    monkeypatch.setattr(providers, "robots_allow", lambda _: True)
    visits = []

    def goto(url, **_):
        route = Mock()
        route.request.url = url
        route.request.method = "GET"
        route.request.is_navigation_request.return_value = True
        route.request.frame.parent_frame = None
        route.fetch.return_value.status = 302 if url == start else 200
        route.fetch.return_value.headers = {"location": target} if url == start else {}
        visits.append(route)
        page.route.call_args.args[1](route)
        route.fetch.assert_called_once()
        assert route.fetch.call_args.kwargs["max_redirects"] == 0
        if url == start:
            route.abort.assert_called_once()
            raise RuntimeError("navigation interrupted")
        page.url = target
        return SimpleNamespace(status=200)

    page.goto.side_effect = goto
    page.evaluate.side_effect = lambda js: (
        ["#345678"]
        if js == providers._CSS_COLORS
        else dict(text="Review planned turbine inspections.", signature="ready", ready=True, interstitial=False)
    )
    page.screenshot.return_value = b"fixture screenshot payload"
    capture = providers.PlaywrightBrowser(tmp_path).capture(start, {"example.org"})
    assert len(visits) == (2 if shared_host else 1)
    if shared_host:
        assert capture["final_url"] == target and capture["capture_status"] == "rendered"
    else:
        assert capture["access"] == "blocked" and "unapproved host" in capture["error"]


def test_new_build_can_resume_known_checkpoint_without_rewriting_approved_evidence(monkeypatch):
    from factory import llm

    s = project()
    old = "f9943f927ee15bc62fe30b6f637fcdcfd6209dc5d9db7c1348e94634c7022789"
    s["meta"]["manifest"] = old
    s["requirements"] = [
        stations.requirement(
            "R1",
            "Retain the original review queue",
            "approved_scope",
            approval={"response": "Approved", "by": "Client"},
        )
    ]
    original_artifact = rules.artifact_digest(s)
    monkeypatch.setattr(type(llm.get_settings()), "model_for", lambda *_: "model/test")
    complete = Mock(return_value='{"features":[],"flow":[],"flow_basis":"inferred","complaints":[]}')
    monkeypatch.setattr(llm, "_complete", complete)
    llm.ask(s, "explorer", schemas.ExplorerOut, {})
    complete.assert_called_once()
    assert s["meta"]["manifest"] == llm.manifest()
    assert s["meta"]["upgraded_from_manifest"] == old
    assert rules.artifact_digest(s) == original_artifact


def test_pending_legacy_brief_approval_can_resume_without_reapproving_edits(drive):
    d = drive(research="off")
    d.until("gate2")
    s = d.state
    for c in s["qa"]["checks"]:
        if c["id"] == "questions":
            c["label"] = "3 to 7 unique questions, each linked"
    assert gates.validate("gate2", {"action": "approve"}, s)["action"] == "approve"
    with pytest.raises(gates.GateError, match="Send edits back"):
        gates.validate("gate2", {"action": "approve", "markdown": "Unexpected revision"}, s)


def test_failed_post_approval_review_keeps_diagnostics_and_retries_locally(drive, monkeypatch):
    d = drive(research="off")
    d.until("gate3")

    def reject(s, _):
        s["meta"]["usage"]["tokens"] += 29
        s["qa"].update(passed=False, issues=[{"step": 17, "message": "Failure condition is missing"}])
        return "QA failure"

    with monkeypatch.context() as m:
        m.setattr(stations, "s19_verifier", reject)
        assert d.gate("gate3", action="client_approved", approver="Dana").status_code == 202
        assert d.wait() == "failed"
    assert d.state["baseline"]
    assert d.state["qa"]["issues"][0]["message"] == "Failure condition is missing"
    assert not d.state["prd"]
    assert d.c.post(f"/api/runs/{d.rid}/retry").status_code == 202
    d.until("completed")
    assert sum(event["type"] == "station.started" and event.get("station") == 1 for event in d.events) == 1
    attempts = [e for e in d.events if e.get("stage") == "post_client"]
    assert [e["type"] for e in attempts] == [
        "station.started",
        "station.failed",
        "station.started",
        "station.completed",
    ]
    _, rejected, _, accepted = attempts
    assert rejected["passed"] is False and rejected["tokens"] == 29
    assert rejected["issues"] == [{"step": 17, "message": "Failure condition is missing"}]
    assert accepted["passed"] is True and accepted["attempt_id"] != rejected["attempt_id"]
    assert d.state["qa"]["issues"] == []


def test_origin_guard_preserves_decided_ideas():
    s = project()
    inn = s["innovation"]
    inn["ideas"] = [
        schemas.Idea(
            id="I1",
            title="Old decision",
            description="Retain review metadata",
            bucket="adopt",
            basis="hypothesis",
            status="accepted",
            approval={"by": "Client", "response": "Accepted"},
        ).model_dump(),
        schemas.Idea(
            id="I2",
            title="Draft",
            description="Copy competitor layout",
            bucket="differentiate",
            basis="hypothesis",
            copied_from_competitor=True,
        ).model_dump(),
    ]
    inn["originality_report"] = {"problems": [{"reason": "Adoption limit"}, {"idea": "I2", "reason": "Copied"}]}
    graph._apply_originality(s, {}, None)
    assert inn["ideas"][0]["status"] == "accepted" and inn["ideas"][0]["approval"]["by"] == "Client"
    assert inn["ideas"][1]["status"] == "blocked"


def test_scout_failure_retries_without_restarting_validated_stations(drive, monkeypatch):
    d = drive()
    failing_search = Mock(side_effect=AgentError("Search rate_limit HTTP 429"))
    with monkeypatch.context() as m:
        m.setattr(stations, "search_provider", lambda _: SimpleNamespace(search=failing_search))
        while d.wait() == "grill":
            d.step("grill")
        assert d.wait() == "failed"
    assert failing_search.call_count == 1
    assert any(e["type"] == "station.failed" and e.get("station") == 8 for e in d.events)
    assert d.c.post(f"/api/runs/{d.rid}/retry").status_code == 202
    d.until("gate1")
    assert d.payload()["candidates"]
    assert sum(e["type"] == "station.started" and e.get("station") == 1 for e in d.events) == 1


def test_export_label_does_not_treat_partial_artifacts_as_ready(client, monkeypatch):
    from factory import api

    s = project()
    s["brief"]["markdown"] = "# Project brief"
    s["prd"] = {"problem": "Review transit changes"}
    s["slices"] = [{"id": "S0", "title": "Draft"}]
    monkeypatch.setattr(
        api,
        "_project_run_state",
        lambda _: (
            SimpleNamespace(
                id="fake",
                status="waiting",
                error=None,
                options={},
                machine_ms=0,
                model_attempts=0,
                metered_responses=0,
            ),
            s,
        ),
    )
    monkeypatch.setattr(api, "_run_log", lambda _: [])
    url = "/api/projects/fake/export"
    assert client.post(url, json={"format": "md", "what": "prd"}).status_code == 409
    assert client.post(url, json={"format": "csv"}).status_code == 409
    assert client.post(url, json={"format": "json", "what": "slices"}).status_code == 409
    text = client.post(url, json={"format": "md", "what": "brief"}).text
    assert "PRD draft is incomplete." in text
    assert "Backlog drafted. Handoff checks are pending or have failed." in text
    assert "## S0:" not in text


@pytest.mark.parametrize("code", [308, 307, 301])
def test_robots_redirect_rechecks_final_policy_and_never_follows_unapproved_hosts(monkeypatch, code):
    url = "https://example.org/review"
    initial = "https://example.org/robots.txt"
    final = "https://example.org/rules/crawlers.txt"
    monkeypatch.setattr(providers, "_address_problem", lambda _: None)
    fetch = Mock(
        side_effect=[
            httpx.Response(code, headers={"location": "/rules/crawlers.txt"}),
            httpx.Response(200, text="User-agent: *\nDisallow: /review"),
        ]
    )
    monkeypatch.setattr(providers.httpx, "get", fetch)
    assert providers.guard(url, {"example.org"}) == "Robots policy disallows this page"
    assert [call.args[0] for call in fetch.call_args_list] == [initial, final]
    assert all(call.kwargs["follow_redirects"] is False for call in fetch.call_args_list)
    fetch.reset_mock()
    fetch.side_effect = None
    fetch.return_value = httpx.Response(code, headers={"location": "https://other.example/rules"})
    assert "redirect blocked" in providers.guard(url, {"example.org"})
    fetch.assert_called_once()
    fetch.side_effect = [
        httpx.Response(code, headers={"location": "/rules/crawlers.txt"}),
        httpx.Response(200, text="User-agent: *\nAllow: /"),
    ]
    assert providers.guard(url, {"example.org"}) is True


@pytest.mark.parametrize("closed", [True, False])
def test_browser_route_teardown_does_not_escape_callback(monkeypatch, tmp_path, closed):
    from asyncio import CancelledError

    class TargetClosedError(RuntimeError):
        pass

    browser = Mock()
    page = browser.new_page.return_value
    playwright = Mock()
    playwright.chromium.launch.return_value = browser
    monkeypatch.setitem(
        sys.modules,
        "playwright.sync_api",
        SimpleNamespace(Error=RuntimeError, Route=Mock, sync_playwright=lambda: nullcontext(playwright)),
    )
    monkeypatch.setattr(providers, "guard", lambda *_: True)
    monkeypatch.setattr(providers, "is_public_url", lambda _: True)
    route = Mock()
    route.request.url = "https://example.org/work"
    route.request.method = "GET"
    route.request.is_navigation_request.return_value = True
    route.request.frame.parent_frame = None
    route.fetch.side_effect = TargetClosedError() if closed else RuntimeError("Fetch failed")
    route.abort.side_effect = CancelledError()

    def goto(*_args, **_kwargs):
        page.route.call_args.args[1](route)
        raise RuntimeError("Navigation failed")

    page.goto.side_effect = goto
    result = providers.PlaywrightBrowser(tmp_path).capture(route.request.url, {"example.org"})
    assert result["access"] == "blocked" and not result.get("screenshot")
    assert ("closed" in result["error"]) is closed
    assert route.abort.call_count == (0 if closed else 1)
    page.screenshot.assert_not_called()


def test_adopt_evidence_needs_distinct_hosts_and_allows_unreported_features(monkeypatch):
    s = project()
    defaults = {"flow": [], "flow_basis": "inferred", "complaints": [], "access": "ok"}
    first = {**defaults, "name": "First", "url": "https://example.org/a", "features": ["Change alerts"]}
    same_host = {**defaults, "name": "Another page", "url": "https://www.example.org/b", "features": ["Change alerts"]}
    independent = {**defaults, "name": "Independent", "url": "https://example.net/c", "features": ["CHANGE ALERTS"]}
    sparse = {**defaults, "name": "Sparse", "url": "https://example.com/d", "features": []}
    monkeypatch.setattr(
        stations,
        "ask",
        lambda *_: schemas.SynthesisOut(
            features=[], matrix=[], flow=[], summary="", table_stakes=["Unsupported consensus"]
        ),
    )
    s["research"]["competitors"] = [first, same_host]
    stations.s10_synthesizer(s, None)
    assert s["research"]["synthesis"]["table_stakes"] == []
    s["research"]["competitors"] += [independent, sparse]
    stations.s10_synthesizer(s, None)
    assert s["research"]["synthesis"]["table_stakes"] == ["Change alerts"]
