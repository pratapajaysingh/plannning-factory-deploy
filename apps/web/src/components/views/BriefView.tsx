"use client";

import { useQuery } from "@tanstack/react-query";
import { Quote } from "lucide-react";
import { Popover } from "radix-ui";
import { useState } from "react";
import { Doc, Empty, StatusChip } from "@/components/ui/bits";
import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/ui/form";
import { Select } from "@/components/ui/select";
import { api, download } from "@/lib/api";
import { STATUS, STATUS_KEYS, type Status } from "@/lib/status";
import type { Brief, FactoryState, Requirement } from "@/lib/types";
import { cn, diffLines } from "@/lib/utils";

export function BriefView({
  projectId,
  state,
  filter,
  onFilter,
}: {
  projectId: string;
  state: FactoryState | undefined;
  filter: Status | "all";
  onFilter: (f: Status | "all") => void;
}) {
  const { data: briefs = [] } = useQuery({ queryKey: ["briefs", projectId], queryFn: () => api.briefs(projectId) });
  const [picked, setPicked] = useState<number | null>(null);
  const [compare, setCompare] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const brief = briefs.find((b) => b.version === picked) ?? briefs.at(-1);
  const previous = brief && briefs.find((b) => b.version === brief.version - 1);

  if (!state) return <Empty title="No brief yet">Start the factory to turn the request into a brief.</Empty>;
  return (
    <div className="grid items-start gap-x-14 gap-y-12 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
      <section>
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <h2 className="sr-only">Project brief</h2>
          {briefs.length > 0 && (
            <Select
              label="Version"
              className="min-h-9"
              value={String(brief?.version)}
              onChange={(v) => setPicked(Number(v))}
              options={briefs.map((b) => ({ value: String(b.version), label: `Version ${b.version}` }))}
            />
          )}
          {previous && (
            <Button size="sm" variant="outline" aria-pressed={compare} onClick={() => setCompare(!compare)}>
              {compare ? "Show brief" : `Compare with v${previous.version}`}
            </Button>
          )}
          {brief && (
            <Button
              size="sm"
              variant="outline"
              onClick={() => download(projectId, { format: "md", what: "brief" }).then(() => setError(null), setError)}
            >
              Download latest
            </Button>
          )}
        </div>
        <ErrorNote error={error} />
        <article>
          {!brief && <p className="text-muted">The Writer has not reached this step yet.</p>}
          {brief && compare && previous && <Changes before={previous} after={brief} />}
          {brief && !(compare && previous) && <Doc>{brief.markdown}</Doc>}
        </article>
      </section>
      <Items state={state} filter={filter} onFilter={onFilter} />
    </div>
  );
}

function Changes({ before, after }: { before: Brief; after: Brief }) {
  const lines = diffLines(before.markdown, after.markdown).filter((l) => l.kind !== "same" && l.text.trim());
  const changes = after.changelog.changes ?? [];
  return (
    <div className="space-y-6">
      <div>
        <h3 className="text-lg font-medium">What changed</h3>
        {after.changelog.summary && <p>{after.changelog.summary}</p>}
        <ul className="mt-3 space-y-3">
          {changes.map((c) => (
            <li key={c.id}>
              <span className="flex flex-wrap items-center gap-1.5">
                {c.from ? <StatusChip status={c.from} /> : <span className="text-muted">New</span>}
                <span aria-label="became">→</span>
                <StatusChip status={c.to} />
              </span>
              <span className="mt-1 block">{c.text}</span>
            </li>
          ))}
        </ul>
      </div>
      <div>
        <h3 className="mb-2 text-lg font-medium">Line by line</h3>
        <ul className="space-y-1 text-sm">
          {lines.map((l, i) => (
            <li key={i} className={cn("rounded px-2 py-1", l.kind === "added" ? "bg-[#17351f]" : "bg-[#451c1c]")}>
              <span className="mr-2 font-medium">{l.kind === "added" ? "Added" : "Removed"}</span>
              {l.text}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

interface Item {
  id: string;
  text: string;
  status: Status;
  req?: Requirement;
}

export function itemsOf(state: FactoryState): Item[] {
  return [
    ...state.requirements.map((r) => ({ id: r.id, text: r.text, status: r.status, req: r })),
    ...state.gaps.filter((g) => !g.resolved_by).map((g) => ({ id: g.id, text: g.title, status: g.kind })),
    ...state.innovation.ideas
      .filter((i) => i.status !== "accepted" && i.status !== "blocked")
      .map((i) => ({ id: i.id, text: i.title, status: "suggested" as const })),
    ...state.research.competitors.map((c, n) => ({
      id: `E${n + 1}`,
      text: c.name,
      status: "market_evidence" as const,
    })),
  ];
}

function Items({
  state,
  filter,
  onFilter,
}: {
  state: FactoryState;
  filter: Status | "all";
  onFilter: (f: Status | "all") => void;
}) {
  const items = itemsOf(state);
  const shown = items.filter((i) => filter === "all" || i.status === filter);
  return (
    <section>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-[1.7rem] leading-tight font-medium tracking-[-0.025em]">Items</h2>
        <Select
          label="Filter items by status"
          className="min-h-9"
          value={filter}
          onChange={(v) => onFilter(v as Status | "all")}
          options={[
            { value: "all", label: `All statuses (${items.length})` },
            ...STATUS_KEYS.map((k) => ({
              value: k,
              label: `${STATUS[k].label} (${items.filter((i) => i.status === k).length})`,
            })),
          ]}
        />
      </div>
      {shown.length === 0 && <p className="text-muted">No items with this status.</p>}
      <ul className="divide-line border-line divide-y border-y">
        {shown.map((i) => (
          <li key={i.id} className="py-3">
            <div className="flex items-start justify-between gap-3">
              <p>{i.text}</p>
              <StatusChip status={i.status} />
            </div>
            {i.req && <Proof req={i.req} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Proof({ req }: { req: Requirement }) {
  if (!req.evidence.length && !req.grill_ref && !req.approval && !req.note) return null;
  return (
    <Popover.Root>
      <Popover.Trigger className="mt-1 inline-flex min-h-8 items-center gap-1.5 text-sm font-medium underline underline-offset-4">
        <Quote aria-hidden className="size-3.5" /> Show proof
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          sideOffset={6}
          collisionPadding={12}
          className="border-line shadow-soft z-50 w-80 space-y-2 rounded-xl border bg-field p-4"
        >
          {req.evidence.map((e) => (
            <blockquote key={e.source_id + e.quote}>
              “{e.quote}”
              <footer className="text-muted text-sm">
                {e.source_id.startsWith("client-") ? "The client's answer" : "The original request"}
              </footer>
            </blockquote>
          ))}
          {req.grill_ref && !req.evidence.length && (
            <p>You answered this in grill question {req.grill_ref.slice(1)}.</p>
          )}
          {req.origin === "suggested" && <p>This started as our suggestion, not as a client request.</p>}
          {req.approval && (
            <p className="text-sm">
              {req.approval.response}, by {req.approval.by}
            </p>
          )}
          {req.note && <p>{req.note}</p>}
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
