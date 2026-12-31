import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { Registry } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";
import { StationDrawer } from "./StationDrawer";

const registry: Registry = {
  rooms: { grill: { name: "Grill Room", color: "#2A9D8F", phase: 2 } },
  stations: [
    { id: 4, name: "Grill Interviewer", game_name: "Griller", room: "grill", kind: "LLM", tier: "strong", description: "Asks one question at a time.", inputs: ["gaps"], outputs: ["grill"], prompt: null, substeps: [] }, // prettier-ignore
  ],
};

beforeEach(() => useRunStore.getState().open("r"));
afterEach(cleanup);

it("shows what a waiting station needs and opens its question", async () => {
  useRunStore
    .getState()
    .push([{ id: 1, run_id: "r", ts: "2026-01-01T00:00:00Z", type: "gate.opened", gate: "grill", payload: {} }], true);
  const onGate = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <StationDrawer
        station={registry.stations[0]!}
        registry={registry}
        state={undefined}
        runId="r"
        onClose={vi.fn()}
        onGate={onGate}
      />
    </QueryClientProvider>,
  );
  expect(screen.getByRole("dialog", { name: /Griller/ })).toBeVisible();
  expect(screen.getByText("Asks one question at a time.")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Answer now" }));
  expect(onGate).toHaveBeenCalledOnce();
});

it("only offers manual retry after automatic recovery exhausts", () => {
  const failure = {
    id: 1,
    run_id: "r",
    ts: "2026-01-01T00:00:00Z",
    type: "station.failed",
    station: 4,
    error: "Deadline",
  };
  useRunStore.getState().push([{ ...failure, retrying: true, duration_ms: 120, tokens: 30 }], true);
  render(
    <QueryClientProvider client={new QueryClient()}>
      <StationDrawer
        station={registry.stations[0]!}
        registry={registry}
        state={undefined}
        runId="r"
        onClose={vi.fn()}
        onGate={vi.fn()}
      />
    </QueryClientProvider>,
  );
  expect(screen.getByText("trying again")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Try this station again" })).not.toBeInTheDocument();
  act(() => useRunStore.getState().push([{ ...failure, id: 2 }], true));
  expect(screen.getByRole("button", { name: "Try this station again" })).toBeEnabled();
});
