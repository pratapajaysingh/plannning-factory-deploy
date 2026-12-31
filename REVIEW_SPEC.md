# Planning Factory reliability review

Review the working tree against the pre-edit state of fd92cb2, which already had uncommitted changes. Include new files. All code paths below are under `apps/api`. The new regression file is `tests/test_planning_integrity.py`. Earlier tests, web changes and older untracked prompts predate this work. No runtime model, routing tier, database migration or frontend change is intended.

## 1. Station 24 deadlines

- **Reproduce** with two consecutive generation deadlines on the same approved revision. Saved events 6130 and 6148 exhausted 120 seconds each. Event 6166 after manual retry completed in 114.993 seconds with findings.
- **Inspect** `factory/graph.py::station`, `factory/stations.py::_review`, `s24_handoff_qa`, `factory/llm.py` and `prompts/implementation_review.v3.md`.
- **Require** at most three live station visits for deadlines, at most four review calls including both parts, with unchanged per-generation timeout and existing inner transport/schema bounds. Each split part gets the complete approved text. All slices stay together. Only this invocation can reuse a completed part. A failure must preserve usage, prior checkpoint and partial findings without setting a pass. Reject on any part's findings. No restart of 1, 22 or 23 for a deadline.
- **Test** `test_two_consecutive_timeouts_do_not_replay_the_pipeline`, `test_local_deadline_recovery` and existing `test_handoff_recovery.py` metering and wall-clock tests.
- **Open** measure real provider latency, usage and split-call durations. Split review increases total possible time and lacks a single simultaneous view of both artifacts on fallback. Check for cross-artifact contradictions against the common baseline. Never infer zero cost from missing usage.

## 2. Executable tracer and repair integrity

- **Reproduce** event 6166's recommendation to depend on later work followed by ordering failures 6205 and 6246. Start with a published record in Given, then add a contradictory edge and repair twice.
- **Inspect** `factory/acceptance.py::tracer_errors`, `factory/stations.py::_apply_slice_repair`, `s23_slicer`, `_invalidate_handoff`, `factory/rules.py::handoff_checks` and its consumers `verified_handoff` and Gate 4. Compare `prompts/slicer.v3.md`, `slice_repair.v2.md` and `implementation_review.v3.md`.
- **Require** a single thin first tracer, S0 for numbered slices, no prerequisite edges and independent fixture setup. All dependencies must exist and point backward. Reject duplicate IDs and cycles. Reorder valid patches stably. Ignore a newly suggested dependency on a previously independent tracer only with explicit fixture setup throughout. Do not discard prior fixes or required traces. Each revision needs a fresh independent verdict and matching digest.
- **Test** `test_repair_order_fixture_and_cycle`, `test_contradictory_edge_on_seeded_tracer_keeps_independent_path`, `test_repeated_repairs_are_reviewed` and existing additive repair and override tests.
- **Open** verify actual fixture executability and production setup coverage. Words like “seeded” cannot prove a fixture works. Check legacy pending reviews for newly required checks before resuming them.

## 3. Time-dependent examples

- **Reproduce** a positive permit case with an old absolute date, inverted frozen clock or expired item dated tomorrow. Snapshot 597 contains 2025 dates.
- **Inspect** `factory/acceptance.py::time_errors`, handoff checks and all three slice/review prompts above.
- **Require** explicit future-relative time or a coherent fixture clock for time-sensitive success, separate expired and boundary behavior as approved. Reject contradictory cases even after trace coverage succeeds. Preserve historical facts unrelated to validity.
- **Test** `test_temporal` and `test_expiry_denial_and_future_success_are_separate`.
- **Open** review non-ISO dates, time zones, multiple timestamps and non-English wording. Deterministic checks recognize a subset of English and ISO forms.

## 4. Evidence and differentiation

- **Reproduce** two reviewed products with different labels for the same operation and a third with another operation. Try a missing label, copied host or tampered quote.
- **Inspect** `factory/schemas.py::MatrixRow`, `factory/rules.py::feature_groups`, `shared_sources`, `package_checks`, stations 10, 12 and 19 and prompts `synthesizer.v3.md`, `ideator.v4.md`, `verifier.v4.md`.
- **Require** semantic rows to bind exact original labels to two distinct named products on independent hosts, retaining each URL and quote. Recheck attribution at package review. A third sparse source cannot veto supported overlap. Reject unsupported adoption and existing functionality presented as novel. Empty categories remain valid.
- **Test** `test_semantic_sources`, `test_shared_behavior_is_not_differentiation` and existing distinct-host, matrix and idea tests.
- **Open** semantic equivalence and paraphrased novelty need live review. Host and name checks cannot establish corporate independence. Legacy URL-only inventories allow literal matches only. Confirm real mappings cite affirmative quotes for the same actor, action and object.

## 5. Compound scope and lifecycle

- **Reproduce** a request to manage resources with only creation tested, or an explicit list of operations missing edit and delete scenarios.
- **Inspect** `factory/acceptance.py::decision_hints` and `behavior`, stations 3, 15–16, 20 and 22–24, `prompts/gap_analyst.v4.md`, `answer_integrator.v3.md` and the slice/review prompts. Existing answer and approval paths remain authoritative.
- **Require** targeted clarification for consequential ambiguity, including downstream effects. Creation does not imply edit or deletion. An incomplete response stays open. Each approved operation needs an observable scenario in a traced slice. Only approved baseline items may enter implementation scope.
- **Test** `test_client_decides_lifecycle_and_access`, `test_behavior_is_more_than_a_trace` and `test_repeated_repairs_are_reviewed`.
- **Open** check live question selection, synonyms, negations, explicit create-only decisions and persistence outcomes. The action matcher is heuristic. Reject scope expansion even if proposed as a QA repair.

## 6. Identity and authorization

- **Reproduce** an actor changing their own resource without proof of control, then provide an unauthorized PM suggestion, partial client reply and final client decision.
- **Inspect** the same decision and acceptance paths as issue 5, especially core_access, client evidence links, `verifier.v4.md` and independent review.
- **Require** a client decision about proof and denial where unresolved. Preserve recommendations separately from PM and client answers. Require approved positive proof, wrong-actor or invalid-proof denial and no unauthorized state change. Do not add an authentication service or invent policy.
- **Test** `test_client_decides_lifecycle_and_access`, `test_behavior_is_more_than_a_trace` and the existing provisional-authority and denial tests in `test_handoff_recovery.py`.
- **Open** verify generated positive and negative cases use actual approved proof for that resource. Keywords alone cannot verify the relationship, actor or unchanged state.

## Verification

Run from `apps/api` with the project environment. The suite uses temporary databases and network guards.

```bash
.venv/bin/python -m pytest -q tests/test_planning_integrity.py tests/test_handoff_recovery.py
.venv/bin/python -m pytest -q -n 3
.venv/bin/ruff check factory tests/test_planning_integrity.py
.venv/bin/ruff format --check factory tests/test_planning_integrity.py
.venv/bin/python -m mypy factory
```

Check `PLANNING_FACTORY_PROGRESS.md` for local sandbox options, UI results, saved-state evidence and remaining live checks. Verify the explicit manifest allowlist in `factory/llm.py` accepts only reviewed v3 origins and the precise destination digest. Do not mutate the saved run or treat mocked provider replies as live evidence.

## Independent review tickets · 2026-12-31 · in progress

The original review conditions above remain in force. The independent cases in `apps/api/tests/test_review_probes.py` reproduced 17 failures and 2 passes on the preserved working tree at `124754f`. A clean model verdict alone must never bypass these checks.

1. **Authorization** — `test_ownership`. Require proof tying the actor to the affected resource. Reject a denial that also deletes or changes it.
2. **Backlog integrity** — `test_unseeded_prerequisite`, `test_duplicate_id_cannot_discard_trace`. Seeding one actor cannot establish unrelated production state. Keep duplicate records visible for rejection and preserve every trace during repair.
3. **Time** — `test_time`, `test_historical_issue_date`. Evaluate validity against the stated clock. A coherent positive example still needs a separate expired denial when required. Preserve unrelated issue dates.
4. **Research** — `test_unrelated_features`, `test_retained_unsupported_adoption`. Reject claims unrelated to the cited operations and recheck retained adoption proposals even when no current evidence supports them.
5. **Lifecycle and gaps** — `test_lifecycle`, `test_operation_scope`, `test_omitted_questions`. Bind operations to the correct resource, respect exclusions and require observable failure handling. Unresolved lifecycle and control decisions must block even when the analyst returns no questions.
6. **Verified exports** — `test_legacy_clean`, `test_pending_legacy_export`. Record explicit versioned evidence only after successful current verification. Preserve verifiable, unchanged archived results. Pending legacy reviews without that evidence must fail verification and return HTTP 409 on export.
7. **Retry limits** — `test_configured_limit`, `test_real_api_exhaustion_resume`. Respect smaller configured budgets including zero. Exhaustion blocks export. Manual retry must resume station 24 with identical artifacts and no upstream replay.

### Integration evidence · 2026-12-31

Paths below are relative to `apps/api`. See the progress log for commands.

1. **Authorization** passed focused checks in `tests/test_authorization.py` and the ownership probe. Inspect `factory/authority.py` and `factory/acceptance.py` for the actor, resource, credential and preservation checks. The narrow English patterns can reject unfamiliar phrasing. Confirm actual proof against the client decision.
2. **Backlog integrity** passed `tests/test_backlog_integrity.py` and both independent probes. Inspect `factory/acceptance.py` and `factory/stations.py` for resource-specific setup, retained traces and duplicate IDs. Confirm fixture executability in the target product.
3. **Time** passed `tests/test_temporal_handoff.py` and the independent time and historical-date probes alongside authorization and backlog checks. Inspect `factory/temporal.py`, `factory/acceptance.py` and `factory/rules.py` for fixture clock comparisons and traced expiry outcomes. Coverage is limited to recognized English and ISO forms.
