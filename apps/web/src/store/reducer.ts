import { GATE_STATION, type GateId } from "@/lib/hotspots";
import type { Status } from "@/lib/status";
import type { OpenGate, RunEvent } from "@/lib/types";

export type StationState = "idle" | "working" | "waiting_human" | "done" | "retrying" | "failed" | "skipped";

export interface StationView {
  state: StationState;
  summary: string;
  message: string;
  error: string;
  attempt: number;
  max: number;
  runs: number;
  durationMs: number;
  tokens: number;
  cost: number;
  unpriced?: boolean;
  at: string;
}

export interface CrateView {
  id: string;
  status: Status;
  label: string;
  at: number;
  from: number;
  createdAt: number;
  /** Id of the event that last moved this crate. */
  movedBy: number;
  /** True when the last trip went back to an earlier station because of a retry. */
  back: boolean;
}

export interface ScoreLine {
  key: string;
  label: string;
  earned: boolean;
}

export interface RunView {
  lastId: number;
  status: "idle" | "running" | "waiting" | "failed" | "completed";
  stations: Record<number, StationView>;
  crates: Record<string, CrateView>;
  gate: OpenGate | null;
  resolvedGates: GateId[];
  quest: { title: string; next: string; phase: number };
  pct: number;
  stars: number;
  breakdown: ScoreLine[];
  summary: string;
  active: number | null;
}

const blank: StationView = {
  state: "idle", summary: "", message: "", error: "", attempt: 0, max: 0, runs: 0, durationMs: 0, tokens: 0, cost: 0, at: "",
}; // prettier-ignore

export const emptyView = (): RunView => ({
  lastId: 0,
  status: "idle",
  stations: Object.fromEntries(Array.from({ length: 24 }, (_, i) => [i + 1, blank])),
  crates: {},
  gate: null,
  resolvedGates: [],
  quest: { title: "Start the factory", next: "", phase: 0 },
  pct: 0,
  stars: 0,
  breakdown: [],
  summary: "",
  active: null,
});

const num = (v: unknown): number => (typeof v === "number" ? v : 0);
const str = (v: unknown): string => (typeof v === "string" ? v : "");

/** The only way game state changes. The same events always give the same map. */
export function reduce(view: RunView, e: RunEvent): RunView {
  if (e.id <= view.lastId) return view; // a reconnect may resend events
  const next: RunView = { ...view, lastId: e.id };
  const n = num(e.station);
  const patch = (id: number, change: Partial<StationView>): void => {
    next.stations = { ...next.stations, [id]: { ...(next.stations[id] ?? blank), ...change } };
  };
  const current = view.stations[n] ?? blank;
  const attemptMetrics = () => ({
    durationMs: current.durationMs + num(e.duration_ms),
    tokens: current.tokens + num(e.tokens),
    cost: current.cost + num(e.cost_usd),
    unpriced: Boolean(current.unpriced || e.cost_unavailable),
  });

  switch (e.type) {
    case "station.started":
      patch(n, {
        state: current.state === "retrying" ? "retrying" : "working",
        runs: current.runs + 1,
        message: "",
        error: "",
        at: e.ts,
      });
      next.status = "running";
      next.active = n;
      break;
    case "station.progress":
      patch(n, { message: str(e.message) });
      break;
    case "station.completed":
      patch(n, {
        state: "done",
        summary: str(e.summary),
        message: "",
        ...attemptMetrics(),
      });
      break;
    case "station.failed": {
      const retrying = e.retrying === true;
      patch(n, { state: retrying ? "retrying" : "failed", error: retrying ? "" : str(e.error), ...attemptMetrics() });
      next.status = retrying ? "running" : "failed";
      next.active = n;
      break;
    }
    case "station.skipped":
      patch(n, { state: "skipped", summary: str(e.reason) });
      break;
    case "crate.created": {
      const at = num(e.at_station);
      next.crates = {
        ...view.crates,
        [str(e.crate_id)]: { id: str(e.crate_id), status: e.status as Status, label: str(e.label), at, from: at, createdAt: at, movedBy: 0, back: false },
      }; // prettier-ignore
      break;
    }
    case "crate.moved": {
      const crate = view.crates[str(e.crate_id)];
      if (crate) {
        const to = num(e.to_station);
        const back = to !== 0 && to < num(e.from_station);
        next.crates = {
          ...view.crates,
          [crate.id]: { ...crate, at: to, from: num(e.from_station), movedBy: e.id, back },
        };
      }
      break;
    }
    case "crate.status_changed": {
      const crate = view.crates[str(e.crate_id)];
      if (crate) next.crates = { ...view.crates, [crate.id]: { ...crate, status: e.to as Status } };
      break;
    }
    case "gate.opened": {
      const name = e.gate as GateId;
      next.gate = { name, payload: (e.payload ?? {}) as Record<string, unknown>, eventId: e.id };
      next.status = "waiting";
      next.active = GATE_STATION[name];
      patch(GATE_STATION[name], { state: "waiting_human" });
      break;
    }
    case "gate.resolved": {
      const name = e.gate as GateId;
      next.gate = null;
      next.status = "running";
      next.resolvedGates = [...new Set([...view.resolvedGates, name])];
      // The Griller keeps working through its questions. Station 20 has not started yet.
      patch(GATE_STATION[name], { state: name === "grill" ? "working" : name === "client" ? "idle" : "done" });
      break;
    }
    case "loop.retry":
      patch(n, { state: "retrying", attempt: num(e.attempt), max: num(e.max) });
      break;
    case "quest.updated":
      next.quest = { title: str(e.title), next: str(e.description), phase: num(e.phase) };
      break;
    case "phase.updated":
      next.pct = num(e.pct);
      break;
    case "score.updated":
      next.stars = num(e.stars);
      next.breakdown = (e.breakdown ?? []) as ScoreLine[];
      break;
    case "run.completed":
      next.status = "completed";
      next.summary = str(e.summary);
      next.active = null;
      break;
  }
  return next;
}

export const reduceAll = (events: RunEvent[], from: RunView = emptyView()): RunView => events.reduce(reduce, from);
