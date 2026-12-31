# Build Checklist: Planning Factory

Mark items as you go. A milestone is done only when its **Exit test** passes in `LLM_MODE=mock`.

## M0: Foundation
- [x] Monorepo created (`apps/web`, `apps/api`, `config`, `docs`)
- [x] `docs/assets/planning-factory.png` present and copied to `apps/web/public/planning-factory.png`
- [x] `.env.example` with every variable from `techstack.md`
- [x] `Makefile` targets: `setup`, `dev`, `test`, `lint`, `e2e`, `seed`
- [x] `docker-compose.yml` (web, api, optional postgres) *(written; Docker is not installed here, so not run)*
- [x] CI workflow (lint + typecheck + tests in mock mode) *(written; not run on GitHub)*
- [x] README with a 5-command quickstart
- **Exit test:** `make setup && make dev` serves web on :3000 and api on :8000 with `/api/health` OK

## M1: API skeleton + event stream
- [x] Pydantic models for state, requirement, gap, question, idea, slice, event
- [x] SQLAlchemy models + Alembic migration (projects, runs, run_events, state_snapshots, briefs, gates, artifacts)
- [x] `config/agents.yaml` registry of all 24 stations (+2b as a sub-step of 2)
- [x] `GET /api/agents` returns the registry
- [x] SSE endpoint with persisted events and `Last-Event-ID` replay
- [x] Fake emitter walks stations 1→24 for UI development
- **Exit test:** curl the SSE stream and see ordered `station.*` events; reconnect with `Last-Event-ID` replays missed ones

## M2: Frontend shell (the game map)
- [x] Map container: image at 16:9, scales responsively, overlay uses percent coordinates
- [x] `hotspots.ts` with all 24 stations (+ station 7 added in the Research Lab) and 4 gate hotspots
- [x] Station badges (number + game name) rendered as overlay chips
- [x] Station state visuals: idle, working (pulse), done (check), failed, waiting (gold ring)
- [x] Room highlight on the active phase (tint from the room color)
- [x] HUD top: title, 5 stars, project progress bar
- [x] HUD bottom-left: "Current Quest" card
- [x] Station drawer: formal name, game name, room, kind, tier, inputs, outputs, last log, "view raw JSON"
- [x] SSE hook plus Zustand store with replay on load
- [x] `?debug=hotspots` overlay shows rectangles and coordinates
- **Exit test:** with the fake emitter, the working glow travels through all 24 stations; clicking any opens the drawer

## M3: Core pipeline (mock mode): Understand → Brief
- [x] Station 1 Intake (text + PDF/DOCX parsing, language, project type)
- [x] Station 2 Extractor (+2b glossary and source map), quotes, IDs
- [x] Station 3 Gap & Conflict Analyst + `config/checklists/*.yaml` (website, mobile_app, generic)
- [x] Station 15 Merger, 16 Question Strategist (3-7 questions), 17 Writer
- [x] Station 18 Programmatic Checks (all checks in `plan.md` §8 that apply here)
- [x] Station 19 Verifier with retry loop (max 2) and a human escalation event
- [x] Gate 2 modal: brief editor, question editor, approve
- [x] Mock fixtures for the dog-groomer example per agent
- **Exit test:** "Uber for dog groomers…" yields a brief with ✅🟡⚠️❓ sections and 3-7 questions; an injected fake quote is caught by check 18

## M4: Grill Mode
- [x] Station 4 loop: self-resolve → pick next question → interrupt → apply answer
- [x] Question card UI: question, why, recommended answer + evidence, options, depends on / unlocks
- [x] Actions: Answer, Don't know, Ask client, Skip, Stop
- [x] Station 5 Integrator updates requirements, glossary, assumptions, gaps, provenance
- [x] PM answers stored as `internally_confirmed` with a grill-session link
- [x] Soft warning at 20 questions; no hard cap
- [x] Stars panel with breakdown tooltip
- **Exit test:** the grill asks one question at a time, a later question changes based on an earlier answer, and "Ask client" items appear in the client packet

## M5: Client loop + versioning
- [x] "Send to client" produces a question packet (Markdown + shareable page)
- [x] Client answer form (`/client/[token]`): answers, accept/defer/reject per suggested idea
- [x] Station 20 maps answers to IDs, stores the exact answer as evidence
- [x] Station 21 versioning, changelog, diff view (v1 vs v2)
- [x] Reconciliation decision: blocking remain / scope changed (research stale) / ready
- [x] Max 2 clarification rounds, then escalate to the PM
- [x] Gate 3 baseline approval, including provisional baseline with named assumptions
- **Exit test:** v1 → client answers → v2 shows upgraded statuses and a changelog; Gate 3 locks the baseline

## M6: Development handoff
- [x] Station 22 PRD Composer (from approved baseline only)
- [x] Station 23 Slicer: vertical slices with acceptance criteria (Given/When/Then), traces, dependencies, exclusions, AFK vs needs-human
- [x] Station 24 Handoff QA: coverage, DAG validity, layer-only slice lint, no unaccepted ideas
- [x] Gate 4 optional approval
- [x] Exports: PRD.md, slices.json, issues.csv, full state.json
- **Exit test:** every approved MVP requirement is covered by at least one slice, and a horizontal "build the DB" slice is rejected by the lint

## M7: Research + innovation (optional branches)
- [x] Station 6 Router (deterministic rules, flags)
- [x] Station 7 Sanitizer (deterministic redaction of client names and secrets)
- [x] Station 8 Scout (search provider abstraction, mock provider)
- [x] Gate 1 modal: approve, edit, add or remove up to five competitors, including zero when no comparable product is found
- [x] Station 9 Explorer ×N in parallel (Playwright capture behind `BROWSER_ENABLED`, computed CSS tokens, vision analysis, review mining) *(parallel run tested in mock mode; live capture not run)*
- [x] Station 10 Synthesizer (matrix, table stakes, Mermaid flow)
- [x] Stations 11-13 (needs, ideas in 4 buckets, scores, MVP/v2/Future)
- [x] Station 14 Originality Guard: ΔE, text similarity, parity cap, provenance, LLM look-alike check, retry loop (max 2)
- [x] Research and Ideas tabs in the UI, with the "reference only" label
- [x] Skip path honest: no market claims when research is skipped
- **Exit test:** a full 24-station run in mock mode; a forced "clone" fixture fails the Guard, then passes after retry

## M8: Live mode + polish
- [x] LiteLLM wiring for all four tiers, structured outputs plus one repair retry *(written; not tried with a real key)*
- [x] Per-run cost and token counter in the UI
- [x] Browser safety: allowlist, step and time caps, prompt-injection handling *(written; no live site visited)*
- [x] Sound toggle, star-earn animation, confetti on baseline approval
- [x] Keyboard and screen-reader support, reduced-motion mode
- [x] Error states for every station (failed, retry, skip)
- [x] Docs: README, architecture diagram, "how to add an agent"
- **Exit test:** one live run with real keys on a sample request, with no unhandled errors **Not done: needs your API key.**

## Cross-cutting quality gates
- [x] Zero `client_confirmed` items without a matching quote (tested)
- [x] No 🔎 or 💡 item can be written into the confirmed set (tested)
- [x] Retries never exceed `MAX_RETRIES` (tested)
- [x] All Pydantic outputs validated; invalid JSON triggers repair, then a clean failure event
- [x] Event replay reproduces the same map state after a page refresh
- [x] Mock mode needs no network and no API keys
- [x] ruff, mypy, eslint, tsc all clean
- [x] Unit tests: checks, router, ΔE, text similarity, slice lint, DAG validation
- [x] E2E (Playwright): intake → grill → gate 2 → client answers → gate 3 → handoff

## Final acceptance (definition of done)
Using the sample input *"We need an app like Uber for dog groomers. Launch soon. Not too expensive."* in mock mode:
- [x] All 24 stations light up in order on the map; skipped branches are visibly bypassed
- [x] The grill asks ≥3 one-at-a-time questions with recommendations
- [x] The client packet contains 3-7 questions
- [x] Brief v2 exists with a changelog; the baseline is approved at Gate 3
- [x] PRD and ≥5 vertical slices exist, S0 being a tracer bullet
- [x] Stars reach 5/5 for the happy path
- [x] Refreshing mid-run restores the exact map state
- [x] `make test` and `make e2e` pass
