"use client";

import { useMutation } from "@tanstack/react-query";
import { useRef } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote } from "@/components/ui/form";
import { api } from "@/lib/api";
import type { GateId } from "@/lib/hotspots";
import type { FactoryState, OpenGate, Project } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";
import { ClientWait } from "./ClientWait";
import { Gate1Competitors } from "./Gate1Competitors";
import { Gate2Review } from "./Gate2Review";
import { Gate3Baseline } from "./Gate3Baseline";
import { Gate4Backlog } from "./Gate4Backlog";
import { GrillCard, type GrillQuestion } from "./GrillCard";

export interface GateForm {
  payload: Record<string, unknown>;
  submit: (body: { action: string } & Record<string, unknown>) => void;
  busy: boolean;
  error: unknown;
}

const TEXT: Record<Exclude<GateId, "grill">, { title: string; description: string }> = {
  gate1: { title: "Approve the competitors", description: "Only these products are studied" },
  originality: { title: "Some ideas look like copies", description: "Two new attempts did not fix them" },
  gate2: { title: "Review the draft brief", description: "Nothing reaches the client until you approve it" },
  client: { title: "Waiting for the client", description: "The questions are ready to share" },
  gate3: { title: "Approve the baseline", description: "Only approved items go into the PRD" },
  gate4: { title: "Approve the backlog", description: "A last look with your tech lead" },
};

export function GateDialogs({
  runId,
  project,
  state,
  open,
  onOpenChange,
  auto,
  onAuto,
}: {
  runId: string;
  project: Project;
  state: FactoryState | undefined;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Suggested answers are being used for the rest of the interview. */
  auto: boolean;
  onAuto: () => void;
}) {
  const gate = useRunStore((s) => s.view.gate);
  const grilling = useRunStore((s) => s.view.stations[4]?.state === "working" && s.view.stations[4].runs > 0);
  const status = useRunStore((s) => s.view.status);
  const active = useRunStore((s) => s.view.active);
  const stationError = useRunStore((s) => (active ? s.view.stations[active]?.error : ""));
  const sending = useRef<number | null>(null);
  const merger = useMutation({
    mutationFn: ({ review, body }: { review: OpenGate; body: Parameters<GateForm["submit"]>[0] }) =>
      api.gate(runId, "gate2", { ...body, review_event_id: review.eventId }),
    onError: (_, { review }) => {
      if (sending.current === review.eventId) sending.current = null;
    },
  });
  const review = merger.variables?.review;
  const newerGate = useRunStore(
    (s) => !!review && s.events.some((e) => e.id > review.eventId && e.type === "gate.opened"),
  );
  const mergerStarted = useRunStore(
    (s) => !!review && s.events.some((e) => e.id > review.eventId && e.type === "station.started" && e.station === 15),
  );
  const revising = !gate && !!review && !newerGate;

  if (gate?.name === "grill" || (!gate && grilling)) {
    const payload = gate?.payload as { question: GrillQuestion; warning: boolean } | undefined;
    return (
      <GrillCard
        key={runId}
        runId={runId}
        question={payload?.question ?? null}
        warning={payload?.warning ?? false}
        log={state?.grill.log ?? []}
        open={open}
        onOpenChange={onOpenChange}
        auto={auto}
        onAuto={onAuto}
      />
    );
  }
  if (!gate && !revising) return null;
  const { title, description } = TEXT[gate?.name ?? "gate2"];
  const currentMerger = gate?.eventId === review?.eventId && !!review;
  return (
    <Dialog kind="dock" open={open} onOpenChange={onOpenChange} title={title} description={description}>
      {revising ? (
        status === "failed" ? (
          <MergerRetry runId={runId} error={stationError || "The draft revision stopped."} />
        ) : (
          <p role="status">
            {active === 15
              ? "Merger is reviewing the open points…"
              : mergerStarted
                ? "Checking the revised draft…"
                : "Sent to Merger. Waiting for the reroute…"}
          </p>
        )
      ) : gate?.name === "client" ? (
        <ClientWait project={project} />
      ) : (
        gate && (
          <Form
            key={gate.eventId}
            runId={runId}
            gate={gate}
            sendToMerger={(body) => {
              if (sending.current === gate.eventId) return;
              sending.current = gate.eventId;
              merger.mutate({ review: gate, body });
            }}
            mergerBusy={currentMerger && (merger.isPending || merger.isSuccess)}
            mergerError={currentMerger ? merger.error : null}
            mergerStatus={
              currentMerger && merger.isPending
                ? "Sending to Merger…"
                : currentMerger && merger.isSuccess
                  ? "Sent to Merger. Waiting for the reroute…"
                  : undefined
            }
          />
        )
      )}
    </Dialog>
  );
}

function MergerRetry({ runId, error }: { runId: string; error: string }) {
  const retry = useMutation({ mutationFn: () => api.retry(runId) });
  return (
    <div className="space-y-3">
      <ErrorNote error={error} />
      <Button disabled={retry.isPending || retry.isSuccess} onClick={() => retry.mutate()}>
        {retry.isPending || retry.isSuccess ? "Retrying…" : "Try this station again"}
      </Button>
      <ErrorNote error={retry.error} />
    </div>
  );
}

function Form({
  runId,
  gate,
  sendToMerger,
  mergerBusy,
  mergerError,
  mergerStatus,
}: {
  runId: string;
  gate: OpenGate;
  sendToMerger: GateForm["submit"];
  mergerBusy: boolean;
  mergerError: unknown;
  mergerStatus?: string;
}) {
  const send = useMutation({
    mutationFn: (body: { action: string } & Record<string, unknown>) => api.gate(runId, gate.name, body),
  });
  const props: GateForm = {
    payload: gate.payload,
    submit: (body) => send.mutate(body),
    busy: send.isPending || send.isSuccess,
    error: send.error,
  };
  if (gate.name === "gate1") return <Gate1Competitors {...props} />;
  if (gate.name === "gate2")
    return (
      <Gate2Review
        {...props}
        submit={(body) => {
          if (body.action === "send_back" && body.step === 15) sendToMerger(body);
          else props.submit(body);
        }}
        busy={props.busy || mergerBusy}
        error={mergerError ?? props.error}
        rerouteStatus={mergerStatus}
      />
    );
  if (gate.name === "gate3") return <Gate3Baseline {...props} />;
  if (gate.name === "gate4") return <Gate4Backlog {...props} />;
  const problems = gate.payload.problems as { reason: string; idea?: string }[];
  return (
    <div className="space-y-4">
      <ul className="list-disc space-y-1 pl-5">
        {problems.map((p, i) => (
          <li key={i}>
            {p.idea && <strong>{p.idea}: </strong>}
            {p.reason}
          </li>
        ))}
      </ul>
      <ErrorNote error={props.error} />
      <Button variant="gate" disabled={props.busy} onClick={() => props.submit({ action: "drop" })}>
        Remove flagged ideas and continue
      </Button>
    </div>
  );
}
