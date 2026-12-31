"use client";

import { ArrowDown, ArrowUp, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Checks, Doc } from "@/components/ui/bits";
import { Choice, ErrorNote, Field, inputClass } from "@/components/ui/form";
import type { Check, Question } from "@/lib/types";
import type { GateForm } from "./GateDialogs";

interface Payload {
  markdown: string;
  questions: Question[];
  checks: Check[];
  issues: { step: number; message: string }[];
  escalated: boolean;
}

export function Gate2Review({ payload, submit, busy, error, rerouteStatus }: GateForm & { rerouteStatus?: string }) {
  const data = payload as unknown as Payload;
  const [markdown, setMarkdown] = useState(data.markdown);
  const [questions, setQuestions] = useState(data.questions);
  const [editing, setEditing] = useState(false);
  const [sorting, setSorting] = useState(false);
  const [back, setBack] = useState(false);
  const [step, setStep] = useState<"15" | "16" | "17">("17");
  const [note, setNote] = useState("");
  const failed = data.checks.filter((c) => !c.passed).length;
  const changed = markdown !== data.markdown || JSON.stringify(questions) !== JSON.stringify(data.questions);
  const blocked = data.escalated || failed > 0 || data.issues.length > 0 || !data.checks.length || !markdown.trim();
  const move = (i: number, by: number): void =>
    setQuestions((q) => {
      const copy = [...q];
      [copy[i], copy[i + by]] = [copy[i + by]!, copy[i]!];
      return copy;
    });

  return (
    <div className="space-y-5">
      {blocked && (
        <p className="border-danger/40 rounded-lg border bg-alert px-4 py-3">
          Approval is blocked until this draft passes review. {data.issues.map((i) => i.message).join(" ")}
        </p>
      )}
      <section>
        <div className="mb-1 flex items-center justify-between">
          <h3 className="font-medium">Questions for the client</h3>
          <Button
            size="sm"
            variant="ghost"
            disabled={process.env.NEXT_PUBLIC_JUDGE_MODE === "true"}
            className="-mr-3"
            onClick={() => setSorting(!sorting)}
          >
            {sorting ? "Done" : "Edit questions"}
          </Button>
        </div>
        <ol className="divide-line border-line divide-y border-y">
          {questions.map((q, i) => (
            <li key={q.id} className="py-3">
              {sorting ? (
                <textarea
                  aria-label={`Question ${i + 1}`}
                  rows={2}
                  className={inputClass}
                  value={q.text}
                  onChange={(e) =>
                    setQuestions(questions.map((x) => (x.id === q.id ? { ...x, text: e.target.value } : x)))
                  }
                />
              ) : (
                <p>
                  {i + 1}. {q.text}
                </p>
              )}
              {sorting ? (
                <div className="mt-1 flex">
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Move question ${i + 1} up`}
                    disabled={i === 0}
                    onClick={() => move(i, -1)}
                  >
                    <ArrowUp aria-hidden className="size-4" />
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Move question ${i + 1} down`}
                    disabled={i === questions.length - 1}
                    onClick={() => move(i, 1)}
                  >
                    <ArrowDown aria-hidden className="size-4" />
                  </Button>
                  <Button
                    size="icon"
                    variant="ghost"
                    aria-label={`Delete question ${i + 1}`}
                    onClick={() => setQuestions(questions.filter((x) => x.id !== q.id))}
                  >
                    <Trash2 aria-hidden className="size-4" />
                  </Button>
                </div>
              ) : (
                <p className="text-muted mt-0.5 text-sm">{q.why}</p>
              )}
            </li>
          ))}
        </ol>
      </section>
      <details open={failed > 0}>
        <summary className="py-1 font-medium">
          {failed
            ? `${failed} of ${data.checks.length} checks failed`
            : `All ${data.checks.length} deterministic checks passed`}
        </summary>
        <div className="mt-2">
          <Checks checks={data.checks} />
        </div>
      </details>
      <details open>
        <summary className="py-1 font-medium">Read the brief</summary>
        <div className="mt-2">
          <Button
            size="sm"
            variant="outline"
            disabled={process.env.NEXT_PUBLIC_JUDGE_MODE === "true"}
            onClick={() => setEditing(!editing)}
          >
            {editing ? "Preview brief" : "Edit brief"}
          </Button>
          {editing ? (
            <textarea
              aria-label="Brief text"
              className={`${inputClass} mt-3 h-[26rem] font-mono text-sm`}
              value={markdown}
              onChange={(e) => setMarkdown(e.target.value)}
            />
          ) : (
            <div className="mt-3 break-words">
              <Doc>{markdown}</Doc>
            </div>
          )}
        </div>
      </details>
      {changed && (
        <p role="status">Local edits need verification. Describe the changes in Send back before approval.</p>
      )}
      <ErrorNote error={error} />
      {back ? (
        <div className="bg-soft space-y-3 rounded-xl p-4">
          <Choice
            legend="Which station should redo its work?"
            value={step}
            onChange={setStep}
            options={[
              { value: "15", label: "Merger: open points" },
              { value: "16", label: "Question Strategist: questions" },
              { value: "17", label: "Writer: brief text" },
            ]}
          />
          <Field label="What should change?">
            {(p) => (
              <textarea
                {...p}
                rows={2}
                className={inputClass}
                value={note}
                readOnly={!!rerouteStatus}
                onChange={(e) => setNote(e.target.value)}
              />
            )}
          </Field>
          {rerouteStatus && <p role="status">{rerouteStatus}</p>}
          <div className="flex gap-2">
            <Button disabled={busy} onClick={() => submit({ action: "send_back", step: Number(step), note })}>
              Send back
            </Button>
            <Button variant="ghost" disabled={!!rerouteStatus} onClick={() => setBack(false)}>
              Cancel
            </Button>
          </div>
        </div>
      ) : (
        <div className="sticky-actions">
          <Button
            variant="gate"
            disabled={busy || blocked || changed}
            onClick={() => submit({ action: "approve", questions, markdown })}
          >
            Approve and open the client page
          </Button>
          <Button variant="outline" onClick={() => setBack(true)}>
            Send back
          </Button>
        </div>
      )}
    </div>
  );
}
