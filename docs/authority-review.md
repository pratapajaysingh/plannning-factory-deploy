# Planning Factory authority and QA handoff

29 December 2026 · Local working tree

## Diagnosis and changed files

The original live run was unavailable for replay. The code paths below explain how the reported results could occur. The paired experiments below use new, offline runs.

| Files relative to the repository | Finding and change |
| --- | --- |
| apps/api/factory/schemas.py, apps/api/factory/stations.py | Station 5 previously recorded every PM answer as internally confirmed and could close an ordinary gap without authority. It now preserves a proposed answer with its grill and gap references. Only authorized answers enter the internal confirmation branch. The writer receives confirmed scope as its requirement input. |
| apps/api/factory/rules.py | The original internal check only tested whether a question ID existed. Insertion and review now check the recorded answer action, authority and gap. Package checks cover resolution and decision links, content, research attribution and historical packets. The digest covers decisions, gaps, interview and innovation data. |
| apps/api/factory/stations.py | Stations 15–16 prevent a merged answer from closing several independent gaps, connect pending proposals to their questions and fill missing decisions up to the configured packet size. Station 20 archives exact responses, ignores duplicate mappings and updates the linked item on resolution. Station 21 fingerprints the archived revision. Baseline promotion requires valid authority even during client approval. |
| apps/api/factory/render.py | The former PM-confirmed heading included entries with a needs-approval suffix. The brief now separates proposals and suppresses invalid PM confirmations. The original empty-heading symptom was not independently reproduced. Numbering is normalized after question selection. |
| apps/api/factory/graph.py, apps/api/factory/gates.py | Gate 2 formerly verified freshness only in judge mode and allowed overrides elsewhere. Approval now requires unchanged content, passing current checks, semantic clearance and a matching digest. Gate 3 checks the archived revision and provenance. Independent baseline verification now runs in every mode before PRD generation. |
| apps/api/prompts/verifier.v1.md, apps/api/prompts/verifier.v2.md, apps/api/prompts/answer_integrator.v1.md | Draft proposals may coexist with open questions. Post-client review uses the historical packet and responses. Partial, conditional and conflicting replies are flagged for follow-up in the integration instructions. |
| apps/api/prompts/explorer.v1.md, apps/api/prompts/explorer.v2.md, apps/api/factory/stations.py | Previously a known product name sufficed for matrix attribution. Live Explorer now retains matching page lines and URLs per feature. Unmatched labels are isolated. Synthesis renders product-specific lists, restricts shared features to those present across sources and filters flow steps. |
| apps/web/src/lib/status.ts, apps/web/src/components/gates/Gate2Review.tsx, apps/web/src/components/gates/Gate3Baseline.tsx | Added proposal status, visible Markdown preview, approval guards for changed or invalid review data, and archived-revision errors. Local edits remain previews. Use Send back with explicit feedback to regenerate and verify. |
| apps/api/tests/test_api.py, apps/api/tests/test_flow.py, apps/api/tests/test_rules.py | Updated expectations for edited packets, unauthorized answers, invalid PM links and cross-product attribution. |
| apps/api/tests/test_authority.py, apps/web/src/components/gates/Gate2Review.test.tsx | Added workflow, lifecycle, stale state, forged authority, research, duplicate mapping, retry and rendered review tests. |

## Repair and escalation

The verifier combines model findings with fixed checks. The earliest implicated station among 15, 16 and 17 determines where regeneration begins. Invalid proof can be demoted during merger repair and its gap reopened. Repeated identical findings stop automatic retries. Evidence, flow and palette failures stop for research review. The QA state retains issue history, targets, dependency and subsequent verification version. Existing retry budgets remain in place. Repair is station-level. A merger retry can regenerate unaffected questions. Research escalation does not launch a new search automatically.

## Paired regression and performance

Both runs used the real in-process API with mock providers and research disabled. The request was “Build a platform where independent musicians can book rehearsal studios, split booking costs among band members, manage equipment requirements and handle cancellations.” The harness supplied “Equal shares” to the first interview question to isolate authority handling. This tests the transition independently of the mock analyst's choice of topic.

| Authorization on Q1 | Draft state | Client link for G1 | Checks passed | Machine time | QA retries |
| --- | --- | --- | --- | --- | --- |
| No | proposed | C1-1 | 14/14 | 1.899 s | 0 |
| Yes | internally_confirmed | none | 14/14 | 2.158 s | 0 |

Both completed with zero model attempts. Reported token counts were unavailable. Station 5 recorded 36 and 16 ms respectively. Stations 15–19 together recorded 7 and 6 ms. These are individual samples, not speedup estimates. No comparable pre-change live measurement was taken. The supplied 19–22 minute and 84–129k token figures are historical context. The 3–5 minute and 20–40k targets remain unverified.

The allocation test separately supplies a specific gap and confirms that a weighted client answer replaces the proposal, closes the gap and retains client evidence. Related scenarios cover warehouse inventory, coursework, delivery routes and expenses. Research tests are separate from the studio run.

## Verification and local reproduction

Run from the repository root with the normal local development dependencies.

```bash
git status --short
(cd apps/api && .venv/bin/python -m pytest -v --tb=short)
(cd apps/api && .venv/bin/python -m pytest -q tests/test_authority.py)
(cd apps/api && .venv/bin/ruff check factory tests && .venv/bin/mypy factory)
(cd apps/web && node ../../node_modules/typescript/bin/tsc --noEmit --incremental false)
(cd apps/web && node ../../node_modules/vitest/vitest.mjs run)
BROWSER_PATH=/usr/bin/brave-browser make e2e
make dev
```

In the local UI, run the quoted request. Give a proposed business rule without checking authority. Verify that the corresponding question remains open, the brief labels the proposal, and an edited or failed packet cannot be approved. Submit a different explicit client decision. Inspect the new brief, approval, PRD and slices for the replacement and original evidence. Repeat with an authorized answer and check that the same gap is not asked again. For a separately authorized live run, inspect each feature against its own source and compare the run performance endpoint with the historical measurements.

## Limitations and compatibility

- This host denies socket creation. Playwright's API server could not bind 127.0.0.1 port 8123. The first ordinary pytest attempts stalled in the AnyIO portal. For in-process tests only, the launcher capped selector waits at 0.5 ms and invoked pytest.main with verbose output and short tracebacks. No selector change was installed in the application.
- Existing pending reviews created under the old digest or without archived revision data need regeneration before approval. There is no bulk migration. The original verification archive was preserved.
- Authority is the existing PM attestation in the interview event. This does not independently authenticate the PM's organizational mandate. Semantic contradiction detection and interpretation of partial answers still depend on model review. Text matching cannot establish entailment or verify an image-only claim. The mock product fixtures use their curated feature lists.
- The workspace exposes an empty read-only .git directory and Git attempts to change to D:/. Status and branch creation were unavailable. No commits, pushes, deployment or paid model calls were made.

## Final results

- API pytest completed with 160 passed in 110.64 seconds, including 10 new authority cases and the in-process studio workflow. The earlier 158-test run preceded the duplicate-mapping and repeated-finding cases.
- Ruff passed. Mypy passed for all 24 source files using a temporary cache.
- TypeScript passed with no emit. Vitest passed 46 tests across four files, including seven new review cases. Prettier passed for all four changed frontend files.
- The browser suite stopped before test execution at server startup. No live model or live research result is claimed.
