"use client";

import { useMutation } from "@tanstack/react-query";
import { RotateCw } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { Registry, RunEvent } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";

const TOLD = ["station.completed", "station.skipped", "loop.retry"];
const linkStyle = "inline-flex min-h-9 items-center rounded-lg px-3 text-sm font-medium";

/** One line that always says what the factory is doing, or what it needs from you. */
export function Notice({
  floating,
  dock,
  error,
  connected,
  replaying,
  demo,
  gateOpen,
  runId,
  registry,
  onGate,
  onTakeOver,
  briefHref,
  backlogHref,
  onDocument,
}: {
  /** On the map it floats over the free space at the bottom, so the factory never changes size. */
  floating: boolean;
  dock: number;
  error: string;
  connected: boolean;
  replaying: boolean;
  demo: boolean;
  gateOpen: boolean;
  runId: string | null;
  registry: Registry;
  onGate: () => void;
  onTakeOver: () => void;
  briefHref: string;
  backlogHref: string;
  onDocument: boolean;
}) {
  const view = useRunStore((s) => s.view);
  const told = useRunStore((s) => s.events.filter((e) => TOLD.includes(e.type)).at(-1));
  const retry = useMutation({ mutationFn: api.retry });
  const name = (id: unknown): string => registry.stations.find((s) => s.id === id)?.game_name ?? "The factory";

  const bar = (tone: string, children: ReactNode, role: "status" | "alert" = "status"): ReactNode => (
    <div
      className={cn(
        "ease-soft flex justify-center transition-transform duration-[1100ms]",
        floating &&
          "pointer-events-none min-[900px]:absolute min-[900px]:inset-x-0 min-[900px]:bottom-5 min-[900px]:z-10",
      )}
      style={floating ? { transform: `translateX(${-dock / 2}px)` } : undefined}
    >
      <div
        role={role}
        className={cn(
          "pointer-events-auto flex w-full flex-wrap items-center justify-center gap-x-4 gap-y-2 px-4 py-2",
          tone,
          floating &&
            "fade-in min-[900px]:shadow-soft min-[900px]:w-auto min-[900px]:max-w-2xl min-[900px]:border-line min-[900px]:rounded-xl min-[900px]:border",
        )}
      >
        {children}
      </div>
    </div>
  );

  if (error) return bar("bg-alert text-danger font-medium", <p>{error}</p>, "alert");
  if (replaying) return told && view.status !== "completed" ? bar("bg-card", <Told event={told} name={name} />) : null;
  if (view.status === "failed") {
    const failed = registry.stations.find((s) => s.id === view.active && view.stations[s.id]?.state === "failed");
    return bar(
      "bg-alert",
      <>
        <span>
          <strong className="font-medium">{failed?.game_name ?? "A station"} stopped.</strong>{" "}
          {failed && view.stations[failed.id]?.error}
        </span>
        <Button size="sm" disabled={!runId || retry.isPending} onClick={() => runId && retry.mutate(runId)}>
          Try this station again
        </Button>
        {retry.error && <span className="text-danger">{retry.error.message}</span>}
      </>,
      "alert",
    );
  }
  if (view.active !== null && view.stations[view.active]?.state === "retrying") {
    return bar("bg-card", <p>{name(view.active)} is retrying.</p>);
  }
  if (!connected) return bar("bg-soft", <p>Connection lost. Trying to connect again.</p>);
  if (view.status === "completed")
    return onDocument || dock > 0
      ? null
      : bar(
          "bg-card",
          <>
            <span>{view.summary}</span>
            <span className="flex gap-2">
              <Link href={backlogHref} className={`${linkStyle} bg-gate text-on-gate hover:bg-gate-light`}>
                Open the backlog
              </Link>
              <Link href={briefHref} className={`${linkStyle} border-control hover:bg-soft border`}>
                See the proof
              </Link>
            </span>
          </>,
        );
  if (demo)
    return bar(
      "bg-card",
      <>
        <span className="font-medium">The demo answers for you and the client</span>
        <Button size="sm" variant="outline" onClick={onTakeOver}>
          Take over
        </Button>
        {told && !gateOpen && <Told event={told} name={name} />}
      </>,
    );
  if (view.gate && !gateOpen)
    return bar(
      "bg-tint",
      <>
        <span className="font-medium">
          {view.gate.name === "client" ? "Waiting for the client's answers" : "The factory needs your decision"}
        </span>
        <Button size="sm" variant="gate" onClick={onGate}>
          {view.gate.name === "client"
            ? "Open client questions"
            : view.gate.name === "grill"
              ? "Answer the question"
              : "Open the decision"}
        </Button>
      </>,
    );
  if (view.gate || view.status !== "running" || !told || onDocument) return null;
  return bar("bg-card", <Told event={told} name={name} />);
}

function Told({ event, name }: { event: RunEvent; name: (id: unknown) => string }) {
  const back = event.type === "loop.retry";
  return (
    <p key={event.id} className="fade-in flex items-start gap-2.5">
      <span className="bg-hud mt-px grid size-5.5 shrink-0 place-items-center rounded-full text-xs font-medium text-white">
        {back ? <RotateCw aria-hidden className="size-3" strokeWidth={2.5} /> : String(event.station ?? "")}
      </span>
      <span>
        <strong className="font-medium">{name(event.station)}</strong>
        {": "}
        {back
          ? `Sent back. ${String(event.reason ?? "")}`
          : String((event.type === "station.skipped" ? event.reason : event.summary) ?? "Done")}
      </span>
    </p>
  );
}
