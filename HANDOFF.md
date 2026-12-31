# Handoff: Planning Factory

This document tracks current evidence, implementation changes and unresolved live verification.

---

## 1. What the App Does, Stack, and Key Files

**Planning Factory** is a 24-station multi-agent LangGraph pipeline that turns a rough client request (text, PDF, or DOCX) into a structured project brief, a client Q&A loop, an approved baseline, a PRD, and vertical-slice backlog issues.

### Stack
- **Backend (`apps/api`):** Python 3.14, FastAPI, LangGraph (`StateGraph` + SQLite checkpointer), SQLAlchemy + Alembic, Pydantic v2, LiteLLM (live mode), Tavily (live search), Playwright (optional browser capture), `pytest`.
- **Frontend (`apps/web`):** Next.js, React, TypeScript, Zustand, Tailwind CSS, Vitest, Playwright E2E.
- **Config (`config`):** YAML station registry, thresholds, and project checklists.

### Key Files and Folders
- `Planning Factory fix checklist.md` — Active fix checklist (Items 1–9).
- `apps/api/factory/graph.py` — LangGraph workflow, retry loops, gate open/wait/apply handlers, `finish`.
- `apps/api/factory/stations.py` — Station implementations (`s1_intake` through `s24_handoff_qa`, `next_grill_question`, `apply_grill_answer`, `approve_baseline`).
- `apps/api/factory/rules.py` — Deterministic checks (`quote_in_source`, `route_research`, `sanitize_query`, `package_checks`, `handoff_checks`, `coverage`, `find_cycle`, `horizontal_slices`).
- `apps/api/factory/gates.py` — Human-gate payload builders and validators (`_grill`, `_gate1`, `_originality`, `_gate2`, `_client`, `_gate3`, `_gate4`).
- `apps/api/factory/schemas.py` — Pydantic contracts for state items, agent outputs, and API payloads.
- `apps/api/factory/api.py` — FastAPI routes (`/api/projects`, `/api/runs`, `/api/client/{token}`, `/api/projects/{pid}/export`, SSE stream).
- `apps/api/factory/render.py` — Markdown and CSV renderers (`brief_markdown`, `packet_markdown`, `prd_markdown`, `slices_markdown`, `issues_csv`).
- `apps/api/factory/game.py` — Progress, crate tracking, and 5-star scoring (`score`).
- `apps/api/factory/mock.py` — Deterministic mock LLM/search responses (`LLM_MODE=mock`).
- `apps/api/factory/settings.py` — `Settings` (`.env` loader) and `get_registry`, `get_thresholds`, `get_checklist`.
- `apps/api/prompts/*.md` — Versioned system prompts (highest `.v*.md` per station is loaded by `apps/api/factory/llm.py`).
- `config/agents.yaml`, `config/thresholds.yaml`, `config/checklists/*.yaml` — Station registry, thresholds, and checklists (`core_loop.yaml`, `generic.yaml`, `mobile_app.yaml`, `website_redesign.yaml`).
- `apps/web/src/components/gates/Gate4Backlog.tsx` — Gate 4 UI (backlog approval & override form).

---

## 2. Commands and Environment Variables

### Commands
- **Setup:** `make setup` (runs `uv sync --extra live` in `apps/api`, `pnpm install`, and `python -m factory.migrate`)
- **Dev servers:** `make dev` (API on `:8000`, web on `:3000`)
- **API tests (mock mode):** `cd apps/api && .venv/bin/python -m pytest -v` (or `make test` for all suites)
- **Lint / E2E:** `make lint`, `make e2e` *(not run in this session)*

### Environment Variable Names (from `.env.example` and `.env`)
`LLM_MODE`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `NVIDIA_NIM_API_KEY`, `GEMINI_API_KEY`, `MODEL_CHEAP`, `MODEL_MID`, `MODEL_STRONG`, `MODEL_VISION`, `RESEARCH_ENABLED`, `BROWSER_ENABLED`, `TAVILY_API_KEY`, `DATABASE_URL`, `ARTIFACT_DIR`, `API_BASE_URL`, `NEXT_PUBLIC_API_BASE_URL`, `WEB_ORIGIN`, `MAX_RETRIES`, `MAX_CLIENT_QUESTIONS`, `MOCK_STATION_DELAY_MS`, `BROWSER_PATH`.

---

## Fedora replay · 29 December 2026

[Live results, recommendations, competitor evidence, idea decisions, briefs and deliverables](docs/live_outputs/verification/fedora-verification.md) for `20261228T185039659394Z`. Recipe and gym completed under simulated approval without overrides. Attendance stopped at Gate 2 after both QA retries. The three cases reported 325,108 tokens combined. Cost was unavailable.

All 11 products had a successful page-text review after 33 image HTTP 503 errors. Each text review passed on the first schema attempt with a direct object. Real wrapper parsing remains unproven. The original image failures persist. Synthesis and the idea stages ran in every case. No ideas were retained.

The attendance glossary used class sessions while confirmed R6 specified school days. Station 17 could not change the definition. Station 18 also matched a forbidden short alias inside its full preferred term. The writer now copies matching confirmed processing definitions and can select a source ID. The checker exempts only occurrences inside the correct term. An offline replay of the saved narrative and glossary verified both fixes and a negative control. QA and overrides are unchanged. An offline check does not certify a new live outcome.

For a targeted rerun use `apps/api/.venv/bin/python scripts/verify_live.py --case attendance`. Omitting the option still runs all three. The sandbox replay in `20261228T195658761813Z` stopped at intake with `Model missing_socksio`. The project HTTP client in this environment could not initialize its SOCKS proxy without socksio. NVIDIA service status cannot be inferred from this local failure.

## 3. Earlier replay · 29 December 2026

[The Fedora run and its deliverables](docs/live_outputs/verification/nemotron-live-review.md) supersede the earlier sandbox-only diagnosis. Run `20261228T175204774988Z` passed 12 brief checks and eight final handoff checks in each case without override, with simulated reviewers. The gym retry corrected missing Given/When/Then criteria in S4. The three requests used 177,579 reported tokens in total. Pricing is unavailable.

All 36 Explorer requests for 12 selected products received HTTP 503. Zero results reached schema validation. Station 10 produced no synthesis and Stations 11–14 were skipped. The logs do not establish the underlying provider cause or prove quota exhaustion. Image input and concurrent requests are plausible contributors. The old trace did not record modality. No claim of first-attempt parsing or genuine zero ideas is justified.

The new code limits simultaneous image requests to one per process while preserving parallel page capture. After an image 503, retries keep the image and schema prompt and omit provider-side JSON mode. After persistent 503s, a separate validated review can use captured page text and reviews if text exists. It records the vision failure and evidence basis. No blank-page fallback is allowed. The verifier now itemizes unmet conditions. Regression tests passed (110 backend and 38 frontend), along with mypy and TypeScript. Sandbox replay `20261228T184047858055Z` failed at DNS before intake, so this recovery path still requires provider-connected testing. Item 1 remains open.

### Prior sandbox verification · 28 December 2026

**Live verification blocked.** See [the replay report](docs/live_outputs/verification/README.md). Item 1 remains open. No current end-to-end Nemotron success has been demonstrated. All four model tiers point to the same Nemotron model. The verifier uses simulated reviewers. No QA override was requested.

### Evidence and discrepancies

- The original handoff reported 74 passing tests and completion of P0. The active checklist had no ticks and the actual baseline was 88 backend tests and 37 frontend tests. Historical successes were separate runs. The original verification README described a different set of DNS failures.
- In `20261228T165722724490Z`, recipe and attendance failed at Station 9 after 49,904 and 52,644 reported tokens. Gym reached Gate 2 after 91,843 reported tokens with zero products and failed brief QA. These are partial counts. The old verifier discarded failure detail and treated unknown prices as zero. No exact exception or QA issue can be recovered from those files.
- Attendance suggested unsupported costs and launch timing. Recipe suggested inconsistent limits. Gym led with a cancellation rule. The plan and UI documentation still required 3–5 products although the configured range was already 0–5. Gate validation lost the fit fields. The original wrapper test proved only a mocked single-key envelope.
- An uncaught worker exception aborted the fan-out. The join previously measured only its own execution, and synthesis included blocked products. No evidence established a thread deadlock. A delay awaiting HTTP headers alone cannot identify provider capacity, quota or the reason for a later failure.

### Changes and limitations

- The Gap Analyst receives coverage metadata rather than fixed live wording. Core gaps take priority and unsolicited missing administrative areas are filtered. The live client round omits fixed closing prompts. Existing Critic checks reject missing assessments, exact repeats and model-identified paraphrases. Semantic grounding, failure coverage, idea novelty and competitor fit still need real-output review.
- The query planner receives original job context. Ranking favors coverage across feature requirements. Scout requires explicit scores and reasons. Gate 1 preserves that evidence and accepts no matches. Empty searches do not call Scout. No selected matches skip optional research and ideas. Failed searches are errors.
- Each Explorer worker keeps its own usage. Exhausted transient or schema errors produce an unreviewed record with no feature claims. Permanent provider errors, budget failures and unexpected exceptions remain fatal. The join checks batch membership, preserves order and aggregates usage. Only reviewed products enter synthesis. With none reviewed, no comparison is generated and the verifier refuses to count that as a successful comparison.
- LiteLLM uses JSON object mode for NIM, explicit bounded transient retries and one schema repair. Wrapper normalization precedes Pydantic validation. Provider pricing failures are tracked separately from known cost. The verifier records elapsed time, structured progress, sanitized failure categories, questions, gate decisions, research, QA, deliverables and reported usage. The brief verifier receives source and reviewed features and cannot pass with outstanding issues.
- Item 4 has automated gate and export evidence. Items 1–3 still require live proof. Item 6 has partial coverage. Items 5 and 7–9 are not signed off. In particular the existing coverage calculation excludes constraints and selected non-buildable areas. The wider checklist also requests three unrelated examples beyond the original case.

### Verification

- Python 3.14.10 in the project virtual environment. Final run passed 107 backend tests, 38 frontend tests, mypy on 23 source files, TypeScript, backend Ruff on changed production code and new tests, and frontend source ESLint. A mock-provider integration test exercised the verifier through real API gates and rejected a QA override.
- This sandbox denied asyncio wakeup socket sends. A temporary out-of-repository adaptation used a local file-descriptor write for the same wakeup. It did not change application logic, test assertions or provider calls. Playwright could not bind the test server to 127.0.0.1 port 8123. Browser checks remain unverified. Git metadata was inaccessible here.
- Final replay `20261228T174820100946Z` stopped at Station 1 on all three requests. The sandbox failed to resolve the provider host. No HTTP status, token usage or cost was returned. Real first-attempt Explorer parsing, proposed answers, deliverables and QA approval remain unverified.

---

## Historical implementation notes

The sections below describe earlier work only. The status above supersedes earlier completion claims, test totals and outstanding defects.

## 4. Files Changed, What Changed, and Why

### Added
- `config/checklists/core_loop.yaml` — Added 5 domain-agnostic core-loop areas (`core_input`, `core_data_source`, `core_processing`, `core_output`, `core_edge_cases`).
- `apps/api/tests/test_checklist_fixes.py` — Added 6 regression tests covering Items 1–4.
- `docs/live_outputs/` — Copied sanitized live run outputs (`summary.json`, `recipe/*`, `gym/*`).
- `HANDOFF.md` — This handoff document.

### Modified
- `config/checklists/generic.yaml`, `config/checklists/mobile_app.yaml`, `config/checklists/website_redesign.yaml` — Lowered `budget` and `deadline` to `blocking: false, impact: 2`.
- `apps/api/factory/settings.py` — Updated `get_checklist()` to merge `core_loop.yaml` into every project type.
- `apps/api/factory/stations.py` —
  - `next_grill_question`: holds back `PROJECT_CONTEXT_AREAS` (`budget`, `deadline`, `approver`, `success`) while product/core-loop gaps remain open.
  - `s7_sanitizer` & `s8_scout`: pass `job` and `requirements`; `s8_scout` drops candidates with `job_fit_score < 3` or empty reason.
  - `s11_abstractor`, `s12_ideator`, `s13_critic`: require valid `client_confirmed` `requirement_id` on needs/ideas, non-empty `job_help` on ideas, Critic `helps_job` judgment, and post-Critic cap of 2 suggested ideas.
- `apps/api/factory/schemas.py` — Added `job_fit_score`/`fit_reason` (`RankedCompetitor`), `requirement_id` (`Need`, `Idea`, `IdeaDraft`), `job_help` (`Idea`, `IdeaDraft`), `helps_job` (`IdeaScore`).
- `apps/api/factory/gates.py` — Required `override=True`, `approver`, and non-empty `note` at Gate 2 (when brief QA failed) and Gate 4 (when handoff QA failed).
- `apps/api/factory/graph.py` — Recorded `brief_override_record` and `handoff_override_record` (`{"by", "reason"}`) in `state["qa"]`.
- `apps/api/factory/api.py` — Blocked backlog export (`409`) in `export()` when handoff QA failed without `handoff_override`.
- `apps/api/factory/mock.py` — Updated `gap_analyst` (ambiguous vague constraints stay `blocking: True` at `impact: 2`), `scout`, `abstractor`, `ideator`, and `critic` to match new schema fields.
- `apps/api/prompts/gap_analyst.v2.md`, `griller.v2.md`, `query_planner.v1.md`, `scout.v2.md`, `abstractor.v1.md`, `ideator.v2.md`, `critic.v1.md` — Aligned prompts with Items 1–3 (removed hardcoded `"analyse or run AI workflows"` from `scout.v2.md`).
- `apps/web/src/components/gates/Gate4Backlog.tsx` — Added `approver` and `note` inputs when `override` is checked on escalated Gate 4.
- `apps/api/tests/test_flow.py` — Strengthened `test_gate4_approval_with_failed_checks_requires_override` (line 290) to pass `approver="Dana", note="Accepted risk"` to match the tightened override validation.

---

## 5. Historical test result and Git status

- **Latest API test run (`cd apps/api && .venv/bin/python -m pytest -v`):** **74 passed in 36.26s** (14 in `test_api.py`, 6 in `test_checklist_fixes.py`, 25 in `test_flow.py`, 29 in `test_rules.py`).
- **Git status:** No `.git` directory exists in the project root or its parent directory; `git` commands fail with `fatal: cannot chdir to 'D:/': No such file or directory`. Therefore branch, last commit, and git-tracked diff are unavailable.

---

## 6. Live Run Results, Token Costs, and Unfixed Problems

Outputs are saved in `docs/live_outputs/` (`summary.json`, `recipe/{brief.md,PRD.md,slices.json,state.json}`, `gym/{brief.md,PRD.md,slices.json,state.json}`). Secret scan found no API keys or tokens in `docs/live_outputs/`.

### Recipe Test Case (`docs/live_outputs/recipe/`)
- **Questions asked:** `Q1` (who uses it: Home cooks), `Q2` (core data source), `Q3` (scaling calculation), `Q4` (edge cases). Zero budget/date/approver questions asked before core loop.
- **Queries:** `"app for home cooks"`, `"portion scaling algorithm for recipes"`, `"recipe ingredient multiplier software"`.
- **Competitors kept (3):** `RecipeFix` (score 4), `ScaledRecipe` (score 4), `EZ Recipe Calc` (score 4). Costing/POS/article results were rejected by Scout.
- **Ideas:** `I1` (`R4`, MVP -> `blocked` by Originality Guard), `I2` (`R3`, `Cut`), `I3` (`R1`, MVP -> `blocked` by Originality Guard), `I4` (`R2`, `Cut`).
- **QA & Handoff:** Brief QA `passed: true` (12/12); Handoff QA `8/8` passed.
- **Usage:** **54,389 tokens**, **$0.028874**.

### Unrelated Request — Gym Class Booking (`docs/live_outputs/gym/`)
- **Questions asked:** `Q1` (users), `Q2` (where service happens), `Q3` (user inputs), `Q4` (data source), `Q5` (processing), `Q6` (output).
- **Queries:** `"app features"`, `"fitness class schedule and reservation software"`, `"gym membership class booking system"`.
- **Competitors kept (3):** `GymMaster` (score 5), `CloudFit` (score 5), `ManageYourGym` (score 5).
- **Ideas:** `I1` (`R3`, MVP -> `blocked` by Originality Guard), `I2` (`R2`, MVP -> `deferred` by client), `I3` (`R4`, `Cut`).
- **QA & Handoff:** Brief QA `passed: true` (12/12); Handoff QA `8/8` passed.
- **Usage:** **62,840 tokens**, **$0.036049**.

### Problems recorded in those earlier runs
1. **Gate 1 blocks when Scout keeps fewer than 3 competitors:** In an earlier `recipe` live attempt, Scout dropped weak matches and returned 1 candidate; `_gate1` in `apps/api/factory/gates.py` rejected it with `422: Choose 3 to 5 competitors.`
2. **Generic first search query (`gym`):** `query_planner` emitted `"app features"` as query 1 because `category` was `"mobile app"`.
3. **Ideas restating requirements & Originality Guard blocking:** In `recipe`, `I1`–`I4` closely restated `R1`–`R4`, and `I1`/`I3` were then `blocked` by Originality Guard, leaving 0 suggested ideas. In `gym`, `I1` was also `blocked`.
4. **`explorer` initial schema warning:** Several live `explorer` calls failed `attempt=0` by wrapping JSON in `"properties": {...}` before succeeding on repair retry.

---

## 7. Earlier uncertainties

- **Frontend / E2E / Lint:** `make lint`, `make e2e`, `vitest`, and `tsc` were **not** run after editing `Gate4Backlog.tsx`.
- **Items 5–9:** Not started or tested yet.
- **Database state:** Live runs wrote test projects/runs into `data/factory.db`.
