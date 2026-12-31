import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { Project } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";
import { GateDialogs } from "./GateDialogs";

const project = {
  id: "project",
  title: "Publishing",
  client_name: "Owner",
  client_token: "",
  created_at: "",
  latest_run: null,
} satisfies Project;
const payload = {
  markdown: "# Draft",
  questions: [],
  checks: [{ id: "links", label: "Decision links", passed: false }],
  issues: [{ step: 15, message: "Review a decision link" }],
  escalated: true,
};

function event(id: number, type: string, data: Record<string, unknown>) {
  act(() => useRunStore.getState().push([{ id, type, run_id: "run", ts: "", ...data }], true));
}

function review() {
  vi.stubGlobal("matchMedia", () => ({ matches: true, addEventListener() {}, removeEventListener() {} }));
  useRunStore.getState().open("run");
  event(1, "gate.opened", { gate: "gate2", payload });
  render(
    <QueryClientProvider client={new QueryClient()}>
      <GateDialogs
        runId="run"
        project={project}
        state={undefined}
        open
        onOpenChange={vi.fn()}
        auto={false}
        onAuto={vi.fn()}
      />
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Send back" }));
  fireEvent.click(screen.getByRole("radio", { name: "Merger: open points" }));
  fireEvent.change(screen.getByLabelText("What should change?"), { target: { value: "Link the review decision." } });
  return screen.getByRole("button", { name: "Send back" });
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each([true, false])("keeps the review visible when the Merger request and event race (%s)", async (eventFirst) => {
  let respond!: (res: Response) => void;
  const fetch = vi.fn(
    (_url: string, _init: RequestInit) =>
      new Promise<Response>((resolve) => {
        respond = resolve;
      }),
  );
  vi.stubGlobal("fetch", fetch);
  const send = review();
  fireEvent.click(send);
  fireEvent.click(send);
  expect(await screen.findByText("Sending to Merger…")).toBeVisible();
  expect(send).toBeDisabled();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls[0]).toEqual([
    expect.stringMatching(/\/runs\/run\/gates\/gate2$/),
    expect.objectContaining({
      method: "POST",
      body: JSON.stringify({
        action: "send_back",
        step: 15,
        note: "Link the review decision.",
        review_event_id: 1,
      }),
    }),
  ]);
  if (!eventFirst) {
    await act(async () => respond(Response.json({ status: "accepted" }, { status: 202 })));
    expect(await screen.findByText("Sent to Merger. Waiting for the reroute…")).toBeVisible();
  }
  event(2, "gate.resolved", { gate: "gate2", action: "send_back" });
  event(3, "station.started", { station: 15 });
  expect(screen.getByRole("heading", { name: "Review the draft brief" })).toBeVisible();
  expect(screen.getByText("Merger is reviewing the open points…")).toBeVisible();
  if (eventFirst) {
    await act(async () => respond(Response.json({ status: "accepted" }, { status: 202 })));
  }
  event(4, "station.failed", { station: 15, error: "Merger failed" });
  expect(screen.getByRole("alert")).toHaveTextContent("Merger failed");
  event(5, "gate.opened", { gate: "gate2", payload: { ...payload, issues: [] } });
  expect(screen.getByRole("heading", { name: "Review the draft brief" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Send back" })).toBeEnabled();
});

it("keeps the Merger choice and note after a rejected request so the reviewer can retry", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ detail: "Please try again" }, { status: 422 }))
    .mockResolvedValueOnce(Response.json({ status: "accepted" }, { status: 202 }));
  vi.stubGlobal("fetch", fetch);
  fireEvent.click(review());
  expect(await screen.findByRole("alert")).toHaveTextContent("Please try again");
  expect(screen.getByRole("radio", { name: "Merger: open points" })).toBeChecked();
  expect(screen.getByLabelText("What should change?")).toHaveValue("Link the review decision.");
  fireEvent.click(screen.getByRole("button", { name: "Send back" }));
  expect(await screen.findByText("Sent to Merger. Waiting for the reroute…")).toBeVisible();
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(fetch.mock.calls[0]).toEqual(fetch.mock.calls[1]);
});
