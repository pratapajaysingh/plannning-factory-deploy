import { describe, expect, it } from "vitest";
import { groupFlights, stacksAt } from "@/components/map/CratesLayer";
import type { RunEvent } from "@/lib/types";
import { emptyView, reduce, reduceAll } from "./reducer";

let id = 0;
const ev = (type: string, data: Record<string, unknown> = {}): RunEvent => ({
  id: ++id,
  run_id: "r",
  ts: "2026-01-01T00:00:00Z",
  type,
  ...data,
});

function story(): RunEvent[] {
  id = 0;
  return [
    ev("station.started", { station: 2 }),
    ev("crate.created", { crate_id: "R1", status: "client_confirmed", label: "Book a groomer", at_station: 2 }),
    ev("crate.created", { crate_id: "R2", status: "client_confirmed", label: "Launch soon", at_station: 2 }),
    ev("station.completed", { station: 2, summary: "Found 2", duration_ms: 40, tokens: 7, cost_usd: 0.5 }),
    ev("crate.moved", { crate_id: "R1", from_station: 2, to_station: 3 }),
    ev("crate.moved", { crate_id: "R2", from_station: 2, to_station: 3 }),
    ev("gate.opened", { gate: "gate2", payload: { markdown: "x" } }),
    ev("score.updated", { stars: 2, breakdown: [] }),
    ev("phase.updated", { pct: 40 }),
  ];
}

describe("run state", () => {
  it("gives the same map however the events arrive", () => {
    const all = story();
    const whole = reduceAll(all);
    const inTwoParts = reduceAll(all.slice(3), reduceAll(all.slice(0, 3)));
    const withRepeats = reduceAll([...all, ...all.slice(2)]);
    expect(inTwoParts).toEqual(whole);
    expect(withRepeats).toEqual(whole);
    expect(whole).toMatchObject({ stars: 2, pct: 40, status: "waiting", gate: { name: "gate2" } });
    expect(whole.stations[19]?.state).toBe("waiting_human");
    expect(whole.stations[2]).toMatchObject({ state: "done", tokens: 7, durationMs: 40, runs: 1 });
  });

  it("goes through every station state", () => {
    let view = emptyView();
    id = 0;
    const step = (type: string, data: Record<string, unknown>) => {
      view = reduce(view, ev(type, { station: 17, ...data }));
      return view.stations[17]?.state;
    };
    expect(view.stations[17]?.state).toBe("idle");
    expect(step("station.started", {})).toBe("working");
    expect(step("loop.retry", { attempt: 1, max: 2 })).toBe("retrying");
    expect(step("station.started", {})).toBe("retrying");
    expect(step("station.failed", { error: "No answer" })).toBe("failed");
    expect(view.status).toBe("failed");
    expect(step("station.started", {})).toBe("working");
    expect(step("station.completed", { summary: "ok" })).toBe("done");
    expect(step("station.skipped", { reason: "Research is off" })).toBe("skipped");
  });

  it("closes a gate and marks its station done", () => {
    const view = reduceAll([...story(), ev("gate.resolved", { gate: "gate2", by: "PM" })]);
    expect(view.gate).toBeNull();
    expect(view.resolvedGates).toEqual(["gate2"]);
    expect(view.stations[19]?.state).toBe("done");
  });

  it("keeps automatic recovery running and meters every attempt once", () => {
    const transient = ev("station.failed", { station: 24, retrying: true, duration_ms: 120, tokens: 30 });
    const retrying = reduce(emptyView(), transient);
    expect(retrying).toMatchObject({ status: "running", active: 24 });
    expect(retrying.stations[24]).toMatchObject({ state: "retrying", tokens: 30, durationMs: 120 });
    const started = reduce(retrying, ev("station.started", { station: 24 }));
    expect(started.stations[24]?.state).toBe("retrying");
    const failed = reduce(started, ev("station.failed", { station: 24, duration_ms: 80, tokens: 10 }));
    expect(failed).toMatchObject({ status: "failed", active: 24 });
    const completed = reduce(failed, ev("station.completed", { station: 24, duration_ms: 25, tokens: 5 }));
    expect(reduce(completed, transient)).toBe(completed);
    expect(completed.stations[24]).toMatchObject({ state: "done", tokens: 45, durationMs: 225 });
  });
});

describe("crates", () => {
  const crates = () => Object.values(reduceAll(story()).crates);

  it("stacks crates of one status at one station", () => {
    expect(stacksAt(crates(), 3)).toMatchObject([{ status: "client_confirmed", count: 2 }]);
    expect(stacksAt(crates(), 2)).toEqual([]);
  });

  it("flies crates with the same route together, once", () => {
    expect(groupFlights(crates(), 0)).toHaveLength(1);
    expect(groupFlights(crates(), 99)).toHaveLength(0);
  });

  it("marks a trip back as a retry", () => {
    const view = reduceAll([...story(), ev("crate.moved", { crate_id: "R1", from_station: 19, to_station: 17 })]);
    expect(view.crates.R1?.back).toBe(true);
    expect(view.crates.R2?.back).toBe(false);
  });
});

it("keeps missing prices visible across station retries", () => {
  const view = reduceAll([
    ev("station.completed", { station: 9, tokens: 90, cost_unavailable: true }),
    ev("station.completed", { station: 9, tokens: 30, cost_usd: 0.5 }),
  ]);
  expect(view.stations[9]?.tokens).toBe(120);
  expect(view.stations[9]?.unpriced).toBe(true);
});

it("discards old-run events and duplicate IDs across replay and live batches", async () => {
  const { useRunStore } = await import("./useRunStore");
  const { open, push } = useRunStore.getState();
  open("r");
  const events = story();
  push([...events, ...events].reverse(), false);
  push(events, true);
  expect(useRunStore.getState().events).toEqual(events);
  open("new");
  push(events, true);
  expect(useRunStore.getState().events).toHaveLength(0);
});
