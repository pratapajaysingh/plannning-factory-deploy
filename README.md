# Planning Factory

Paste a vague client message. 24 stations on a live factory map turn it into an approved brief, a PRD and issues your developers can start on. Every confirmed requirement is backed by the client's own words, and code checks that.

![The factory map](docs/assets/planning-factory.png)

## Start

You need Python 3.14 (or `uv`), Node 24 or newer, and Git. No API keys.

```
git clone <this repository> planning-factory
cd planning-factory
make setup
make dev
```

Then open the address it prints, normally http://localhost:3000. If port 8000 or 3000 is taken, it uses the next free one.
On Windows there is no `make`, so `make.cmd` stands in for it: type `.\make setup` in PowerShell.

| Command | What it does |
|---|---|
| `make test` | API tests and web unit tests |
| `make lint` | ruff, mypy, eslint, prettier and tsc |
| `make e2e` | The full flow in a real browser, with accessibility scans |
| `make seed` | Adds the sample project |

A three-minute script for judges is in [docs/demo.md](docs/demo.md).

## How it works

```mermaid
flowchart LR
  subgraph Web["apps/web (Next.js)"]
    Map[Map, gates and views]
    Store[Run store]
  end
  subgraph API["apps/api (FastAPI)"]
    REST[REST]
    SSE[Event stream]
    Graph[LangGraph workflow, 24 stations]
    Rules[Checks in plain code]
  end
  DB[(SQLite or Postgres)]
  Map -- decisions --> REST --> Graph
  Graph --> Rules
  Graph -- events and state --> DB
  DB --> SSE --> Store --> Map
  Graph -. live mode .-> LLM[Model provider]
  Graph -. live mode .-> Search[Search and browser]
```

- **The event log is the truth.** The map is built only from stored events. That is why a refresh or a replay gives the same picture.
- **People decide at the gates.** The workflow saves itself and stops until someone answers. A restart does not lose it.
- **Code guards the claims.** Quotes, originality, scope and slices are checked by `rules.py` and `originality.py`, not by a model.

| Folder | Content |
|---|---|
| `config/` | Stations, thresholds and gap checklists |
| `apps/api/factory/` | Workflow, checks, API |
| `apps/api/prompts/` | One versioned prompt per model station |
| `apps/web/src/lib/hotspots.ts` | Every coordinate on the map |
| `docs/` | Specification, [decisions](docs/decisions.md), [checklist](docs/checklist.md) |

## Demo mode and live mode

Demo mode is the default. It uses no network. For the sample request it plays prepared answers. For any other text it uses simple rules, so quotes and gaps come from what you typed, but the wording is plain and the market data is made up.

For live mode, copy `.env.example` to `.env`, set `LLM_MODE=live`, your provider key and one model for each tier. Add `TAVILY_API_KEY` for research. Live mode has not been tried with a real key yet.

## How to add an agent

1. Add the station to `config/agents.yaml`: id, names, room, kind, tier, inputs and outputs.
2. If it uses a model, add `apps/api/prompts/<name>.v1.md` and its output model in `schemas.py`.
3. Write `sNN_name(state, emitter)` in `stations.py`. It changes the state and returns one summary sentence. Use `ask()` for the model call: it validates the output and repairs it once.
4. Add demo output in `mock.py`.
5. Connect it in `graph.py`, and add its crates to `PULLS` in `game.py` if work should travel to it.
6. Place it in `apps/web/src/lib/hotspots.ts`. Open a project with `?debug=hotspots` and click the map to read coordinates.
7. Run `make test`, `make lint` and `make e2e`. Tests that expect 24 stations will tell you what else to update.

## Before you put it online

There is no login. Anyone who can reach the server can see every project. Add sign-in at `get_current_user` in `api.py` first. Client links are secret addresses: whoever has the link can answer.
