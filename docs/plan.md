# Plan: Planning Factory

## 1. Product in one paragraph

A user (the PM) pastes or uploads a vague client request. A 24-station "factory" of agents processes it:
- **Understand** the request, with verbatim quotes and a glossary.
- Find **gaps**, then **grill the PM** one question at a time.
- Optionally run **market research** and **original innovation ideas**, with anti-clone checks.
- Produce **client questions** and a **draft brief**, then **verify** it.
- Iterate with client answers and version the brief, then get a **baseline approval**.
- Hand off a **PRD and vertical-slice issues** for development.

The UI is an isometric game: rooms, robot workers, crates that move along the pipeline, quests, stars, and human gates.

## 2. Golden rules (enforced in code, not only prompts)

1. **No quote, no requirement.** A `client_confirmed` item must have an evidence quote that string-matches the source text.
2. **Separate state buckets.** Market evidence (🔎) and suggestions (💡) never appear under confirmed requirements.
3. **PM answers aren't client quotes.** They are `internally_confirmed` with a grill-session link, and they need authority or client validation before entering approved scope.
4. **Accepted suggestions record who, when and the supporting response.** They are never relabeled as original client requests.
5. **No market claims if research was skipped.** Honest wording: "No competitor in our research offers X."
6. **PRD and slices come only from the approved baseline.**
7. **Retry loops stop after 2 attempts and escalate to a human.**
8. **Deterministic checks beat LLM review** wherever possible.

## 3. Status taxonomy (shared by backend, frontend, crates)

| Key | Icon | Crate color | Meaning | Enters approved scope? |
|---|---|---|---|---|
| `client_confirmed` | ✅ | green | In the original request or a client answer, with quote | Yes |
| `internally_confirmed` | 🧑‍💼 | blue | PM-supplied with source (grill session) | Only with approval authority |
| `assumed` | 🟡 | yellow | System inference or proposed default | No |
| `ambiguous` / `missing` / `conflicting` | ⚠️ ❓ ❌ | orange/red | Unresolved | No (becomes a question) |
| `market_evidence` | 🔎 | teal | Observed in research | No (reference) |
| `suggested` | 💡 | purple | Our idea | No until accepted |
| `approved_scope` | 🏅 | gold | Explicitly accepted by client or authorized PM | Yes |

## 4. The 24 stations (agent registry)

`kind`: LLM, CODE, TOOL, HUMAN. Game names are from the reference image.

| # | Formal name | Game name | Room | Kind | Tier | Output |
|---|---|---|---|---|---|---|
| 1 | Intake & Normalize | Intake | Mailroom | CODE+LLM | cheap | cleaned text, language, project type |
| 2 | Requirement Extractor (+2b Glossary & Source Map) | Extractor | Mailroom | LLM | strong | requirements with quotes and IDs, glossary, source map |
| 3 | Gap & Conflict Analyst | Gap Analyst | Grill Room | LLM | strong | gaps, vague terms, conflicts |
| 4 | PM Grill Mode | Griller | Grill Room | LLM+HUMAN | strong | one question at a time, with recommendation |
| 5 | Answer Integrator + Gap Refresh | Integrator | Grill Room | LLM | mid | updated state and provenance |
| 6 | Clarity & Research Router | Router | Lobby | CODE | none | route: research / skip |
| 7 | Query Planner + Sanitizer | Sanitizer *(new hotspot)* | Research Lab | LLM+CODE | cheap | safe generic queries |
| 8 | Competitor Discovery | Scout | Research Lab | TOOL | cheap | ranked candidates |
| 🚪 | **Gate 1:** PM approves up to five competitors, including zero when no comparable product is found | | Research Lab | HUMAN | | approved list |
| 9 | Research Explorer ×N (Browser, Design, Pain-Point) | Explorer | Research Lab | TOOL+LLM | mid/vision | features, flows, CSS tokens, complaints |
| 10 | Research Synthesizer | Synthesizer | Research Lab | LLM | strong | matrix, table stakes, flows |
| 11 | Pattern Abstractor | Abstractor | Idea Studio | LLM | strong | needs and jobs-to-be-done |
| 12 | Opportunity & Design Ideator | Ideator | Idea Studio | LLM | strong | Adopt/Improve/Differentiate/Avoid ideas, 3 design directions |
| 13 | Feasibility & Fit Critic | Critic | Idea Studio | LLM | strong | scores, MVP/v2/Future, cuts |
| 14 | Originality Guard | Originality Guard | Idea Studio | CODE+LLM | mid | ΔE, text similarity, parity, provenance report |
| 15 | Gap Merge & Decision Builder | Merger | Writing Room | LLM | mid | merged gaps and decisions |
| 16 | Client Question Strategist | Question Strategist | Writing Room | LLM | strong | 3-7 ranked questions |
| 17 | Draft Brief Writer | Writer | Writing Room | LLM | mid | brief markdown |
| 18 | Programmatic Checks | Checker | Writing Room | CODE | none | check report |
| 19 | Verifier / QA | QA | Writing Room | LLM | strong | issues and pass/fail |
| 🚪 | **Gate 2:** PM review | | Writing Room | HUMAN | | edited brief and questions |
| 20 | Client Answer Integrator | Answer Integrator | Client Lounge | LLM | strong | mapped answers, idea decisions |
| 21 | Reconciliation + Versioning | Archivist | Client Lounge | CODE+LLM | mid | brief vN, changelog |
| 🚪 | **Gate 3:** baseline approval | | Client Lounge | HUMAN | | approved baseline |
| 22 | PRD Composer | PRD Composer | Dev Handoff Bay | LLM | strong | PRD |
| 23 | Vertical-Slice Issue Planner | Slicer | Dev Handoff Bay | LLM | strong | slices with acceptance criteria |
| 24 | Handoff QA | Handoff QA | Dev Handoff Bay | CODE+LLM | mid | coverage and slice lint report |
| 🚪 | **Gate 4 (optional):** PM + tech lead | | Dev Handoff Bay | HUMAN | | approved backlog |

## 5. Workflow graph

```
START → 1 → 2(+2b) → 3 → 4(grill loop) → 5 → 6
6 ──skip──────────────────────────────► 15
6 ──research──► 7 → 8 → GATE1 → 9×N → 10 → 11 → 12 → 13 → 14
                                         14 ──fail (max 2)──► 12
                                         14 ──pass──► 15
15 → 16 → 17 → 18 → 19 ──fail (max 2)──► responsible step (15/16/17)
19 ──pass──► GATE2 → (send questions to client) → [wait]
client answers → 20 → 21 → decision:
   blocking remain  → 3 → 15 → 16 → 17 → 18 → 19 → GATE2 (max 2 client rounds, then escalate)
   scope changed    → mark research stale → optional 6
   ready            → GATE3 → 22 → 23 → 24 → (GATE4) → END
```

Grill loop (station 4): one question per iteration. Before asking, self-resolve from state and research. Pick the highest-impact question whose dependencies are resolved. PM actions: `answer | dont_know | ask_client | skip | stop`. Stop when the PM can't add more high-value information. There is **no arbitrary question cap**. A soft warning appears at 20 questions.

Router (6) is deterministic: research runs only if `RESEARCH_ENABLED`, the product category is clear (extractor confidence ≥ threshold), and the run option isn't `off`.

## 6. Data model (JSON state in `state_snapshots`, plus relational tables)

Shared state keys: `meta`, `source`, `requirements[]`, `glossary[]`, `gaps[]`, `conflicts[]`, `grill{log[]}`, `research{queries, competitors[], synthesis}`, `innovation{needs, pain_points, ideas[], hero_idea, design_directions[], originality_report}`, `decisions[]`, `questions[]`, `brief{version, markdown}`, `qa{retries, issues, checks}`, `client_rounds[]`, `baseline{approved_by, at, assumptions[]}`, `prd`, `slices[]`, `changelog[]`, `score{stars, breakdown}`.

Tables: `projects`, `runs`, `run_events` (append-only, drives the SSE and replay), `state_snapshots` (versioned), `briefs` (versions), `gates` (pending and resolved), `artifacts` (screenshots, exports).

## 7. API (FastAPI)

```
GET  /api/health
GET  /api/agents                          registry (id, names, room, kind, tier)
POST /api/projects                        {title, raw_text, files[]}
GET  /api/projects | /api/projects/{id}
POST /api/projects/{id}/runs              {research: auto|on|off, innovation: bool, llm_mode}
GET  /api/runs/{id}                       status + current station + quest
GET  /api/runs/{id}/state                 full shared state
GET  /api/runs/{id}/events                SSE stream (supports Last-Event-ID replay)
GET  /api/runs/{id}/gates                 pending gates
POST /api/runs/{id}/gates/{gate}          resolve gate (payload per gate type)
POST /api/runs/{id}/grill/answer          {qid, action, answer?}
POST /api/projects/{id}/client-answers    {round, answers[], idea_decisions[]}
GET  /api/projects/{id}/briefs[/{ver}]
GET  /api/projects/{id}/prd | /slices
POST /api/projects/{id}/export            {format: md|json|csv}
```

### SSE event contract

```
event: station.started     {station, at}
event: station.progress    {station, message, pct?}
event: station.completed   {station, summary, duration_ms}
event: station.failed      {station, error}
event: crate.created       {id, status, label, at_station}
event: crate.moved         {id, from_station, to_station}
event: crate.status_changed{id, from, to}
event: gate.opened         {gate, payload}
event: gate.resolved       {gate, by}
event: loop.retry          {loop, attempt, max}
event: quest.updated       {title, description, phase}
event: phase.updated       {phase, pct}
event: score.updated       {stars, breakdown}
event: run.completed       {summary}
event: run.paused          {reason}   // waiting for gate or client
```

Every event has `id` (monotonic), `run_id`, `ts`, and is persisted, so refreshing the page replays the run.

## 8. Deterministic checks (station 18, 14, 24)

- Every `client_confirmed` quote is found in the source text (normalized whitespace string match).
- Every `internally_confirmed` item links to a grill-log entry.
- No `market_evidence` or `suggested` item is in the confirmed set.
- Every competitor claim has a reachable `evidence_url` or a screenshot file, or `access: blocked`. Flows are labeled `observed` or `inferred`.
- Palette values come from computed CSS.
- Every idea links to a need, pain, analogy or is marked `hypothesis`.
- Accepted ideas have approval evidence.
- Questions: 3-7, deduplicated, each linked to a gap or decision.
- Glossary terms used consistently (flag banned synonyms).
- Originality: palette ΔE ≥ threshold, text similarity ≤ threshold, parity (adopt share) ≤ cap, `copied_from_competitor` is rejected.
- Handoff: every approved MVP requirement is covered by ≥1 slice, the dependency graph is a DAG, no layer-only slices, and no unaccepted 💡 in slices.
- Retry counters ≤ `MAX_RETRIES`.

Thresholds live in `config/thresholds.yaml`.

## 9. Game layer (derived from state, no extra truth)

- **Crates:** one per requirement, gap, idea, evidence item or question. Color is from status. They physically move between stations.
- **Quest:** the current objective (e.g. "Grill the PM"), derived from the active station or gate.
- **Progress bar:** completed phases ÷ active phases (skipped optional phases don't count against the user).
- **Stars (0-5):** one star each for:
  1. Zero ungrounded confirmed items
  2. Zero blocking gaps at baseline
  3. QA passed without a retry (or the retry resolved it)
  4. Originality passed (or research honestly skipped)
  5. Handoff coverage 100% with no horizontal slices

## 10. Milestones

| M | Deliverable | Demo |
|---|---|---|
| M0 | Monorepo, config, docker/make, CI skeleton, image in place | `make dev` boots both apps |
| M1 | API skeleton, DB, registry, SSE with a fake event emitter | Map lights up from fake events |
| M2 | Frontend shell: map, hotspots, HUD, station drawer, event replay | Click any of 24 stations |
| M3 | Core graph in mock mode: stations 1-5, 15-19, Gate 2 | Request in, draft brief out |
| M4 | Grill Mode UI and loop, deterministic checks, stars | Interactive grill, check report |
| M5 | Client loop (20, 21), versioning, Gate 3, version diff | Brief v1 → v2 → baseline |
| M6 | Handoff (22-24), Gate 4, exports | PRD + slices, export |
| M7 | Research + innovation (6-14), Gate 1, Originality Guard | Full 24-station run in mock mode |
| M8 | Live LLM mode, optional Playwright/Tavily, polish, sound, e2e, README | Real run with keys |

Every milestone ends with tests passing in mock mode and the app runnable.

## 11. Risks and mitigations

| Risk | Mitigation |
|---|---|
| Hallucinated requirements | Quote rule enforced in code, status buckets, verifier |
| Cloned competitor ideas | Abstract → diverge process, Originality Guard |
| Hotspots misaligned with the image | Percent coordinates, `?debug=hotspots` overlay, a single coordinates file |
| Long runs and refreshes | Persisted events and checkpointer, replay on reconnect |
| Cost blowups | Tier config, mock mode, per-run cost cap, research optional |
| Browser agent safety | Allowlist, step and time caps, untrusted-content handling |
| Scope creep | Non-goals list; optional branches behind flags |
