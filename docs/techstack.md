# Tech Stack: Planning Factory

Goal: a game-like web app where 24 "agent workers" turn a vague client request into a verified brief, optional market research and ideas, and a PRD with vertical-slice issues. A live isometric factory map shows the work.

Pin versions at install time (latest stable). Don't add anything not listed here without a reason.

## 1. Architecture at a glance

```
Browser (Next.js) ──REST──► FastAPI ──► LangGraph workflow ──► LLM provider(s)
        ▲                      │              │
        └────── SSE events ◄───┘              ├─► Playwright / search (optional research)
                               │              └─► deterministic checks (Python)
                          Postgres / SQLite (state, events, briefs, versions)
                          Local disk or S3 (screenshots, exports)
```

- Two deployable apps in one monorepo: `apps/web` and `apps/api`.
- The backend is the source of truth. The frontend only renders state and sends human decisions (gates).
- Live updates use **Server-Sent Events** (one-way stream, simple, proxy-friendly). WebSockets are not needed.

## 2. Frontend (`apps/web`)

| Concern | Choice | Why |
|---|---|---|
| Framework | **Next.js (App Router) + TypeScript (strict)** | Routing, SSR where useful, a standard ecosystem |
| Styling | **Tailwind CSS + shadcn/ui (Radix)** | Fast, accessible modals, drawers, tabs |
| Animation | **Framer Motion** | Crate movement, pulses, star-earn effects, drawer transitions |
| Map rendering | **The reference PNG as a background + absolutely positioned SVG/DOM overlay** (percent coordinates) | No game engine, scales with the container, easy to debug |
| Client state | **Zustand** | Small store fed by SSE events |
| Server state | **TanStack Query** | REST caching and mutations |
| Forms/validation | **react-hook-form + zod** | Gate forms, project intake |
| Markdown | **react-markdown + remark-gfm + mermaid** | Brief and PRD rendering, flow diagrams |
| Icons | **lucide-react** + emoji for status | Matches the status taxonomy |
| Sound (optional) | **howler.js**, off by default | Stamp, ding, star sounds |
| Testing | **Vitest + Testing Library**, **Playwright** (e2e) | Unit and full-flow tests |

Not using: Three.js, Unity/Godot, Phaser, Redux. The image is the world, and the overlay does the game logic.

## 3. Backend (`apps/api`)

| Concern | Choice | Why |
|---|---|---|
| Language/runtime | **Python 3.12+** | Best agent and LLM tooling |
| API | **FastAPI + Uvicorn** | Async, typed, SSE support |
| Schemas | **Pydantic v2** | Shared contract, structured LLM outputs |
| Orchestration | **LangGraph** (with checkpointer) | Loops, parallel fan-out, human interrupts, pause and resume |
| LLM access | **LiteLLM** (provider-agnostic) | Switch between Anthropic, OpenAI and others via env |
| Structured output | Provider JSON/tool mode + Pydantic validation + 1 repair retry | Reliable agent outputs |
| DB | **SQLite (dev) / Postgres (prod)** via **SQLAlchemy 2 + Alembic** | Zero-setup dev, solid prod |
| Checkpointer | LangGraph SQLite/Postgres saver | Resume a run after a human gate |
| Search (optional) | **Tavily** (fallback: Serper/Brave) | Built for agents |
| Browser (optional) | **Playwright (Python)** | Screenshots, text, computed CSS tokens |
| Page to text | `trafilatura` (fallback: Playwright inner text) | No paid dependency required |
| Color distance | **coloraide** (CIEDE2000) | Originality Guard palette check |
| Text similarity | n-gram Jaccard by default; optional `sentence-transformers` | Offline-capable |
| File parsing | `pypdf`, `python-docx`, `pytesseract` (optional OCR) | Intake |
| Config | YAML (`config/`) + `pydantic-settings` | Checklists and thresholds live outside prompts |
| Logging/tracing | `structlog` + optional **Langfuse** | Debuggable agent steps |
| Testing | **pytest + pytest-asyncio + httpx**, **ruff**, **mypy** | Quality gates |

## 4. Model tiers (configured by env, not hardcoded)

| Tier | Used by | Env var |
|---|---|---|
| `cheap` | Intake, Query Planner, formatting | `MODEL_CHEAP` |
| `mid` | Integrators, Writer, Merge, Archivist | `MODEL_MID` |
| `strong` | Extractor, Gap Analyst, Grill, Ideator, Critic, Verifier, PRD, Slicer | `MODEL_STRONG` |
| `vision` | Design Analyst | `MODEL_VISION` |

**Mock mode (`LLM_MODE=mock`) is a required, first-class feature.** Every agent has a deterministic fixture response (the dog-groomer example), so the app runs end-to-end with no API keys, powers demos, and makes tests deterministic.

## 5. Dev and ops

| Concern | Choice |
|---|---|
| Monorepo | `pnpm` workspace for web; `uv` for Python; root `Makefile` |
| Containers | `docker-compose.yml`: `web`, `api`, `postgres` (profile `prod`); dev defaults to SQLite and needs no Docker |
| CI | GitHub Actions: lint, typecheck, unit tests, e2e in mock mode |
| Secrets | `.env` files, never committed. `.env.example` is committed |
| Formatting | Prettier + ESLint (web), ruff (api) |

## 6. Environment variables (`.env.example`)

```
LLM_MODE=mock                # mock | live
LLM_PROVIDER_KEYS=...        # provider-specific keys (OPENAI_API_KEY / ANTHROPIC_API_KEY)
MODEL_CHEAP=
MODEL_MID=
MODEL_STRONG=
MODEL_VISION=
RESEARCH_ENABLED=true        # master switch for Phases 3-4
BROWSER_ENABLED=false        # Playwright capture (needs `playwright install`)
TAVILY_API_KEY=
DATABASE_URL=sqlite:///./data/factory.db
ARTIFACT_DIR=./data/artifacts
API_BASE_URL=http://localhost:8000
NEXT_PUBLIC_API_BASE_URL=http://localhost:8000
MAX_RETRIES=2
```

## 7. Security and safety defaults

- Web content is **untrusted data**: strip instructions, never give browser agents secrets or client data.
- Domain allowlist, 15 steps, 2 minutes and a cost cap per competitor.
- Never bypass CAPTCHAs or paywalls. Respect robots.txt. No account creation or purchases.
- Sanitize search queries (no client names or confidential details). This is deterministic code, not an LLM.
- Uploaded files are size and type limited, and stored outside the web root.
- No auth in the MVP (single-user, local). Leave a clean seam (`get_current_user` dependency) for later.

## 8. Explicit non-goals (v1)

Multi-tenant auth, billing, real-time multi-user editing, a native mobile app, a 3D engine, and pushing issues to GitHub/Linear/Jira (export to Markdown/JSON/CSV only; connectors are a later milestone).
