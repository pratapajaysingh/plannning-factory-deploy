"use client";

import { Check, Download } from "lucide-react";
import { useState } from "react";
import { Checks, Doc, Empty, Heading } from "@/components/ui/bits";
import { Button } from "@/components/ui/button";
import { ErrorNote } from "@/components/ui/form";
import { download } from "@/lib/api";
import type { FactoryState } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";

const FILES = [
  { label: "PRD and issues (Markdown)", body: { format: "md", what: "prd" } },
  { label: "Issues (CSV)", body: { format: "csv" } },
  { label: "Issues (JSON)", body: { format: "json", what: "slices" } },
  { label: "Completed run (JSON)", body: { format: "json", what: "state" } },
] as const;

export function BacklogView({
  projectId,
  runId,
  state,
}: {
  projectId: string;
  runId: string | null;
  state: FactoryState | undefined;
}) {
  const [error, setError] = useState<unknown>(null);
  const completed = useRunStore((s) => s.view.status === "completed");
  if (!state?.prd)
    return <Empty title="No backlog yet">The PRD and issues are written after the baseline is approved.</Empty>;
  return (
    <div className="space-y-10">
      <div className="flex flex-wrap gap-2">
        {FILES.map((f) => (
          <Button
            key={f.label}
            variant="outline"
            disabled={f.body.format === "json" && f.body.what === "state" && !completed}
            onClick={() => download(projectId, f.body, runId).then(() => setError(null), setError)}
          >
            <Download aria-hidden className="size-4" /> {f.label}
          </Button>
        ))}
      </div>
      <ErrorNote error={error} />
      <div className="grid items-start gap-x-14 gap-y-12 lg:grid-cols-2">
        <article>
          <Doc>{state.prd.markdown}</Doc>
        </article>
        <section>
          <Heading note={state.qa.handoff_comment}>Issues</Heading>
          <ol className="divide-line border-line divide-y border-y">
            {state.slices.map((s) => (
              <li key={s.id} id={s.id} className="py-6">
                <h3 className="text-lg font-medium">
                  {s.id}: {s.title}
                </h3>
                <p className="mt-1">{s.goal}</p>
                <ul className="mt-3 space-y-1.5">
                  {s.acceptance.map((a) => (
                    <li key={a} className="flex gap-2.5">
                      <Check aria-hidden className="text-muted mt-1 size-4 shrink-0" strokeWidth={1.75} />
                      <span>{a}</span>
                    </li>
                  ))}
                </ul>
                <dl className="text-muted mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-sm">
                  <dt>Delivers</dt>
                  <dd>{s.traces.join(", ")}</dd>
                  <dt>Needs first</dt>
                  <dd>{s.depends_on.join(", ") || "Nothing. Start here."}</dd>
                  {s.excludes.length > 0 && (
                    <>
                      <dt>Not included</dt>
                      <dd>{s.excludes.join(", ")}</dd>
                    </>
                  )}
                  <dt>Who</dt>
                  <dd>{s.mode === "needs_human" ? "Needs a person to decide something" : "Can run unattended"}</dd>
                </dl>
              </li>
            ))}
          </ol>
          <div className="mt-8">
            <Heading>Handoff checks</Heading>
            <Checks checks={state.qa.handoff} />
          </div>
        </section>
      </div>
    </div>
  );
}
