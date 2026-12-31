"use client";

import { useState } from "react";
import { Checks } from "@/components/ui/bits";
import { Button } from "@/components/ui/button";
import { ErrorNote, Field, inputClass } from "@/components/ui/form";
import type { Check, Slice } from "@/lib/types";
import type { GateForm } from "./GateDialogs";

export function Gate4Backlog({ payload, submit, busy, error }: GateForm) {
  const { slices, checks, comment, escalated } = payload as unknown as {
    slices: Slice[];
    checks: Check[];
    comment: string;
    escalated: boolean;
  };
  const [changing, setChanging] = useState(false);
  const [note, setNote] = useState("");
  const [approver, setApprover] = useState("");
  const [override, setOverride] = useState(false);
  return (
    <div className="space-y-5">
      <p className={escalated ? "text-danger" : ""}>{comment}</p>
      {escalated && <Checks checks={checks.filter((c) => !c.passed)} />}
      <ol className="border-line divide-line divide-y border-y">
        {slices.map((s) => (
          <li key={s.id} className="grid grid-cols-[2rem_1fr] gap-x-2 py-3">
            <span className="text-muted tabular-nums">{s.id}</span>
            <span>
              {s.title}
              <span className="text-muted block text-sm">
                Delivers {s.traces.join(", ")}
                {s.mode === "needs_human" && ". Needs a person to decide"}
              </span>
            </span>
          </li>
        ))}
      </ol>
      <ErrorNote error={error} />
      {changing ? (
        <div className="space-y-3">
          <Field label="What should change?">
            {(p) => (
              <textarea {...p} rows={2} className={inputClass} value={note} onChange={(e) => setNote(e.target.value)} />
            )}
          </Field>
          <div className="flex gap-2">
            <Button disabled={busy || !note.trim()} onClick={() => submit({ action: "request_changes", note })}>
              Send to the Slicer
            </Button>
            <Button variant="ghost" onClick={() => setChanging(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="sticky-actions">
          {escalated && process.env.NEXT_PUBLIC_JUDGE_MODE !== "true" && (
            <div className="w-full space-y-3">
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={override} onChange={(e) => setOverride(e.target.checked)} />
                Approve anyway with failed checks
              </label>
              {override && (
                <div className="grid gap-2 sm:grid-cols-2">
                  <Field label="Your name">
                    {(p) => (
                      <input
                        {...p}
                        className={inputClass}
                        value={approver}
                        onChange={(e) => setApprover(e.target.value)}
                      />
                    )}
                  </Field>
                  <Field label="Reason for override">
                    {(p) => (
                      <input {...p} className={inputClass} value={note} onChange={(e) => setNote(e.target.value)} />
                    )}
                  </Field>
                </div>
              )}
            </div>
          )}
          <Button
            variant="gate"
            disabled={busy || (escalated && (!override || !approver.trim() || !note.trim()))}
            onClick={() => submit({ action: "approve", ...(escalated ? { override, approver, note } : {}) })}
          >
            Approve the backlog
          </Button>
          <Button variant="outline" onClick={() => setChanging(true)}>
            Request changes
          </Button>
        </div>
      )}
    </div>
  );
}
