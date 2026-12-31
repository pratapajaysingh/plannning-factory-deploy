"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { STATE_LABEL } from "@/components/map/Hotspot";
import { Checks, StatusChip } from "@/components/ui/bits";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import type { FactoryState, Registry, RunEvent, Station } from "@/lib/types";
import { dateTime, duration, plural } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";

function summarize(value: unknown): string {
  if (Array.isArray(value)) return plural(value.length, "item");
  if (value && typeof value === "object") return plural(Object.keys(value).length, "field");
  return value === null || value === undefined ? "Empty" : String(value);
}

function Data({ title, keys, state }: { title: string; keys: string[]; state: FactoryState | undefined }) {
  return (
    <section>
      <h3 className="mb-1.5 font-medium">{title}</h3>
      {keys.map((key) => (
        <details key={key} className="border-line border-b py-2 last:border-0">
          <summary className="flex justify-between gap-3">
            <span className="capitalize">{key.replaceAll("_", " ")}</span>
            <span className="text-muted">{state ? summarize(state[key]) : "No data yet"}</span>
          </summary>
          {state && (
            <pre className="mt-2 max-h-64 overflow-auto rounded-lg bg-soft p-3 text-xs" tabIndex={0}>
              {JSON.stringify(state[key], null, 2)}
            </pre>
          )}
        </details>
      ))}
    </section>
  );
}

const line = (e: RunEvent): string => {
  if (e.type === "station.started") return "Started";
  if (e.type === "station.progress") return String(e.message);
  if (e.type === "station.failed") return `${e.retrying ? "Retrying" : "Failed"}: ${String(e.error)}`;
  if (e.type === "loop.retry") return `Try again, attempt ${String(e.attempt)} of ${String(e.max)}`;
  if (e.type === "station.skipped") return `Skipped. ${String(e.reason)}`;
  return String(e.summary ?? "Done");
};

const KIND: Record<string, string> = {
  LLM: "AI model",
  CODE: "Code",
  "CODE+LLM": "Code and AI model",
  "LLM+CODE": "AI model and code",
  "LLM+HUMAN": "AI model and you",
  TOOL: "Tool",
  "TOOL+LLM": "Tool and AI model",
};

export function StationDrawer({
  station,
  registry,
  state,
  runId,
  onClose,
  onGate,
}: {
  station: Station | null;
  registry: Registry;
  state: FactoryState | undefined;
  runId: string | null;
  onClose: () => void;
  onGate: () => void;
}) {
  return (
    <Dialog
      kind="dock"
      open={station !== null}
      onOpenChange={(open) => !open && onClose()}
      title={
        station && (
          <span className="flex items-center gap-2.5">
            <span className="bg-hud grid size-8 shrink-0 place-items-center rounded-full text-base text-white">
              {station.id}
            </span>
            {station.game_name}
          </span>
        )
      }
      description={station?.name}
    >
      {station && (
        <Body key={station.id} station={station} registry={registry} state={state} runId={runId} onGate={onGate} />
      )}
    </Dialog>
  );
}

function Body({
  station,
  registry,
  state,
  runId,
  onGate,
}: {
  station: Station;
  registry: Registry;
  state: FactoryState | undefined;
  runId: string | null;
  onGate: () => void;
}) {
  const view = useRunStore((s) => s.view.stations[station.id]);
  const crates = useRunStore((s) => s.view.crates);
  const events = useRunStore((s) => s.events);
  const retryEligible = useRunStore((s) => s.view.status === "failed" && s.view.active === station.id);
  const [message, setMessage] = useState("");
  const [showPrompt, setShowPrompt] = useState(false);
  const prompt = useQuery({
    queryKey: ["prompt", station.id],
    queryFn: () => api.prompt(station.id),
    enabled: showPrompt,
  });
  if (!view) return null;
  const room = registry.rooms[station.room];
  const log = events.filter((e) => e.station === station.id && /^(station|loop)\./.test(e.type)).slice(-20).reverse(); // prettier-ignore
  const made = Object.values(crates).filter((c) => c.createdAt === station.id);
  const checks =
    station.id === 24 ? state?.qa.handoff : station.id === 18 || station.id === 19 ? state?.qa.checks : undefined;
  const report = station.id === 14 ? state?.innovation.originality_report : null;
  const live = state?.meta.llm_mode === "live";

  const copy = async (): Promise<void> => {
    const data = Object.fromEntries(station.outputs.map((k) => [k, state?.[k]]));
    try {
      await navigator.clipboard.writeText(JSON.stringify(data, null, 2));
      setMessage("Copied.");
    } catch {
      setMessage("Your browser blocked copying.");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <p className="flex items-center gap-2">
          <span aria-hidden className="size-3 rounded-full" style={{ background: room?.color }} />
          {room?.name}
        </p>
        <p className="text-muted mt-1 text-sm">
          {KIND[station.kind] ?? station.kind}
          {station.tier !== "none" && `, ${station.tier} model`}
        </p>
        {station.substeps.map((s) => (
          <p key={s.id} className="text-muted text-sm">
            Includes {s.id}: {s.name}
          </p>
        ))}
      </div>
      <div className="rounded-xl bg-soft px-4 py-3">
        <p className="font-medium capitalize">
          {STATE_LABEL[view.state]}
          {view.attempt > 0 && ` (attempt ${view.attempt} of ${view.max})`}
        </p>
        {(view.error || view.message || view.summary) && (
          <p className="mt-0.5">{view.error || view.message || view.summary}</p>
        )}
        {view.at && (
          <p className="text-muted mt-1 text-sm">
            {dateTime(view.at)}
            {view.durationMs > 0 && `, took ${duration(view.durationMs)}`}
            {view.tokens > 0 && `, ${view.tokens.toLocaleString()} reported tokens`}
          </p>
        )}
        {view.state === "waiting_human" && (
          <Button variant="gate" className="mt-3" onClick={onGate}>
            Answer now
          </Button>
        )}
        {view.state === "failed" && retryEligible && runId && (
          <Button className="mt-3" onClick={() => void api.retry(runId).catch((e: Error) => setMessage(e.message))}>
            Try this station again
          </Button>
        )}
      </div>
      <section>
        <h3 className="mb-1 font-medium">What it does</h3>
        <p>{station.description}</p>
      </section>
      <Data title="Inputs" keys={station.inputs} state={state} />
      <Data title="Outputs" keys={station.outputs} state={state} />
      {made.length > 0 && (
        <section>
          <h3 className="mb-2 font-medium">Items it produced</h3>
          <ul className="space-y-2">
            {made.map((c) => (
              <li key={c.id}>
                <details>
                  <summary className="flex items-center gap-2">
                    <StatusChip status={c.status} />
                    <span className="truncate">{c.label}</span>
                  </summary>
                  <p className="text-muted mt-1 text-sm">
                    {c.id}: {c.label}
                  </p>
                </details>
              </li>
            ))}
          </ul>
        </section>
      )}
      {checks && checks.length > 0 && (
        <section>
          <h3 className="mb-2 font-medium">Checks</h3>
          <Checks checks={checks} />
        </section>
      )}
      {report && (
        <section>
          <h3 className="mb-2 font-medium">Checks</h3>
          <Checks
            checks={
              report.passed
                ? [
                    {
                      id: "ok",
                      label: "Color distance, wording, share of common features and sources all pass",
                      passed: true,
                      detail: "",
                    },
                  ]
                : report.problems.map((p, i) => ({
                    id: String(i),
                    label: p.idea ?? p.direction ?? "Mix of ideas",
                    passed: false,
                    detail: p.reason,
                  }))
            }
          />
        </section>
      )}
      <section>
        <h3 className="mb-2 font-medium">Log</h3>
        {log.length === 0 && <p className="text-muted">Nothing has happened here yet.</p>}
        <ol className="space-y-1.5">
          {log.map((e) => (
            <li key={e.id} className="flex gap-3 text-sm">
              <time className="text-muted shrink-0 tabular-nums">{new Date(e.ts).toLocaleTimeString()}</time>
              <span>{line(e)}</span>
            </li>
          ))}
        </ol>
      </section>
      <div className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" disabled={!state} onClick={() => void copy()}>
          Copy JSON
        </Button>
        {live && station.prompt && (
          <Button size="sm" variant="outline" onClick={() => setShowPrompt(!showPrompt)}>
            {showPrompt ? "Hide prompt" : "View prompt"}
          </Button>
        )}
      </div>
      <p role="status">{message}</p>
      {showPrompt && prompt.data && (
        <pre className="rounded-lg bg-soft p-3 text-sm whitespace-pre-wrap">{prompt.data.prompt}</pre>
      )}
    </div>
  );
}
