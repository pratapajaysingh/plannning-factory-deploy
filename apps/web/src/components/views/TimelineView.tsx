"use client";

import Link from "next/link";
import { STATE_LABEL } from "@/components/map/Hotspot";
import { Empty, Heading } from "@/components/ui/bits";
import { GATES, type GateId } from "@/lib/hotspots";
import type { Registry, RunEvent } from "@/lib/types";
import { duration } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";

export function describe(e: RunEvent, registry: Registry): string | null {
  const name = registry.stations.find((s) => s.id === e.station)?.game_name ?? "";
  const gate =
    GATES.find((g) => g.id === (e.gate as GateId))?.label ?? (e.gate === "client" ? "Client answers" : "Copied ideas");
  switch (e.type) {
    case "station.completed":
      return `${name}: ${String(e.summary)}`;
    case "station.failed":
      return `${name} ${e.retrying ? "is retrying" : "failed"}: ${String(e.error)}`;
    case "station.skipped":
      return `${name} was skipped`;
    case "loop.retry":
      return `${name} tries again, attempt ${String(e.attempt)} of ${String(e.max)}`;
    case "gate.opened":
      if (e.gate === "grill") {
        const { question } = e.payload as { question: { text: string } };
        return `The Griller asked: ${question.text}`;
      }
      return `${gate}: waiting`;
    case "gate.resolved":
      if (e.gate === "grill") return null; // the answers are in the grill log
      return `${gate}: answered by ${String(e.by)}`;
    case "run.completed":
      return String(e.summary);
    default:
      return null;
  }
}

export function TimelineView({
  registry,
  runId,
  projectId,
}: {
  registry: Registry;
  runId: string | null;
  projectId: string;
}) {
  const events = useRunStore((s) => s.events);
  const stations = useRunStore((s) => s.view.stations);
  if (!runId || !events.length)
    return <Empty title="Nothing has happened yet">Every step of the run is listed here.</Empty>;
  const lines = events.map((e) => ({ e, text: describe(e, registry) })).filter((x) => x.text);
  const tokens = Object.values(stations).reduce((n, s) => n + s.tokens, 0);
  const unavailable = Object.values(stations).some((s) => s.unpriced);
  const cost = Object.values(stations).reduce((n, s) => n + s.cost, 0);
  return (
    <div className="grid items-start gap-12 lg:grid-cols-[1.2fr_1fr]">
      <section>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <Heading
            note={
              tokens
                ? `${tokens.toLocaleString()} tokens, ${unavailable ? "cost unavailable" : `about $${cost.toFixed(2)}`}`
                : "No usage reported."
            }
          >
            Stations
          </Heading>
          <Link
            href={`/projects/${projectId}?replay=${runId}`}
            className="border-control bg-card inline-flex min-h-11 items-center rounded-lg border px-4 font-medium hover:bg-soft"
          >
            Replay this run
          </Link>
        </div>
        <div className="border-line overflow-x-auto border-y" tabIndex={0} role="region" aria-label="Station run times">
          <table className="w-full min-w-[32rem] text-left">
            <thead className="border-line border-b text-sm">
              <tr>
                <th className="p-3">Station</th>
                <th className="p-3">Status</th>
                <th className="p-3 text-right">Runs</th>
                <th className="p-3 text-right">Time</th>
                <th className="p-3 text-right">Tokens</th>
                <th className="p-3 text-right">Cost</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {registry.stations.map((s) => {
                const v = stations[s.id];
                return (
                  <tr key={s.id} className="border-b border-line last:border-0">
                    <th scope="row" className="px-3 py-2 font-medium">
                      {s.id}. {s.game_name}
                    </th>
                    <td className="px-3 py-2">{v && STATE_LABEL[v.state]}</td>
                    <td className="px-3 py-2 text-right">{v?.runs}</td>
                    <td className="px-3 py-2 text-right">{v && v.durationMs > 0 ? duration(v.durationMs) : ""}</td>
                    <td className="px-3 py-2 text-right">{v?.tokens || ""}</td>
                    <td className="px-3 py-2 text-right">
                      {v?.unpriced ? "Unavailable" : v?.cost ? `$${v.cost.toFixed(3)}` : ""}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>
      <section>
        <Heading>What happened</Heading>
        <ol className="space-y-2.5">
          {lines.map(({ e, text }) => (
            <li key={e.id} className="flex gap-3">
              <time className="text-muted shrink-0 text-sm leading-6 tabular-nums">
                {new Date(e.ts).toLocaleTimeString()}
              </time>
              <span>{text}</span>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
