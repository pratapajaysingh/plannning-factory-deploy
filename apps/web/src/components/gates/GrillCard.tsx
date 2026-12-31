"use client";

import { useMutation } from "@tanstack/react-query";
import { type ComponentProps, useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote, inputClass, Toggle } from "@/components/ui/form";
import { api, type GrillAnswer } from "@/lib/api";
import type { GrillEntry } from "@/lib/types";
import { cn } from "@/lib/utils";

export interface GrillQuestion {
  qid: string;
  text: string;
  why: string;
  recommended: string;
  evidence: string;
  options: string[];
  depends_on: string[];
  unlocks: string[];
}

const ACTION: Record<string, string> = {
  dont_know: "You did not know, so this is an assumption for now",
  ask_client: "Will ask the client",
  skip: "Skipped",
};

/** One question at a time. Choosing an answer sends it, so most questions take one click. */
export function GrillCard({
  runId,
  question,
  warning,
  log,
  open,
  onOpenChange,
  auto,
  onAuto,
}: {
  runId: string;
  question: GrillQuestion | null;
  warning: boolean;
  log: GrillEntry[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  auto: boolean;
  onAuto: () => void;
}) {
  const [authority, setAuthority] = useState(false);
  const send = useMutation({ mutationFn: (body: GrillAnswer) => api.grill(runId, body) });
  return (
    <Dialog
      kind="dock"
      open={open}
      onOpenChange={onOpenChange}
      title={question ? `Question ${question.qid.slice(1)}` : "Thinking about the next question"}
      eyebrow={question !== null}
    >
      {question ? (
        <Interview
          key={question.qid}
          q={question}
          authority={authority}
          onAuthority={setAuthority}
          warning={warning}
          sent={send.isSuccess && send.variables.qid === question.qid}
          busy={send.isPending}
          error={send.error}
          auto={auto}
          onAuto={onAuto}
          onSend={send.mutate}
        />
      ) : (
        <p role="status" className="text-muted py-10">
          Choosing what to ask next…
        </p>
      )}
      {log.length > 0 && (
        <details className="border-line mt-5 border-t pt-3" open={auto}>
          <summary className="py-1 font-medium">Decisions so far: {log.length}</summary>
          <ol className="mt-2 space-y-3">
            {[...log].reverse().map((e) => (
              <li key={e.qid}>
                <p className="text-muted text-sm">{e.title}</p>
                <p>{e.answer ?? ACTION[e.action]}</p>
              </li>
            ))}
          </ol>
        </details>
      )}
    </Dialog>
  );
}

function Interview({
  q,
  authority,
  onAuthority,
  warning,
  sent,
  busy: sending,
  error,
  auto,
  onAuto,
  onSend,
}: {
  q: GrillQuestion;
  authority: boolean;
  onAuthority: (on: boolean) => void;
  warning: boolean;
  sent: boolean;
  busy: boolean;
  error: unknown;
  auto: boolean;
  onAuto: () => void;
  onSend: (body: GrillAnswer) => void;
}) {
  const [text, setText] = useState("");
  const [picked, setPicked] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  const busy = sending || sent;
  const options = [...new Set([q.recommended, ...q.options])];
  const act = (action: GrillAnswer["action"], answer?: string): void => {
    setPicked(answer ?? "");
    onSend({ qid: q.qid, action, answer, has_authority: authority });
  };
  // The button that was pressed is gone with the last question, so the keyboard would lose its place.
  useEffect(() => {
    if (document.activeElement === document.body) heading.current?.focus({ preventScroll: true });
  }, []);

  return (
    <div className="fade-in">
      <h3
        ref={heading}
        tabIndex={-1}
        className="text-[1.8rem] leading-[1.14] font-medium tracking-[-0.03em] text-balance outline-none"
      >
        {q.text}
      </h3>
      <p className="text-muted mt-3 text-[1.05rem]">{q.why}</p>
      <ul className="mt-5 space-y-2">
        {options.map((o, i) => (
          <li key={o}>
            <button
              type="button"
              disabled={busy}
              onClick={() => act("answer", o)}
              className={cn(
                "bg-field hover:border-control block min-h-12 w-full rounded-xl border px-4 py-3 text-left text-[1.05rem] leading-snug transition-colors",
                i === 0 ? "border-gate bg-tint hover:border-gate-light" : "border-line",
                picked && picked !== o && "opacity-50",
                picked === o && "border-gate",
              )}
            >
              {i === 0 && <span className="text-accent mb-0.5 block text-sm font-semibold">Suggested</span>}
              {o}
              {i === 0 && <span className="text-muted mt-1.5 block text-[0.925rem]">{q.evidence}</span>}
            </button>
          </li>
        ))}
      </ul>
      {auto ? (
        <p role="status" className="mt-5 font-medium">
          Using the suggested answers…
        </p>
      ) : (
        <>
          <form
            className="mt-4 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (text.trim()) act("answer", text.trim());
            }}
          >
            <input
              aria-label="Your own answer"
              placeholder="Type your own answer"
              autoComplete="off"
              className={cn(inputClass, "min-h-12 rounded-xl px-4")}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
            {text.trim() && (
              <Button type="submit" className="min-h-12" disabled={busy}>
                Answer
              </Button>
            )}
          </form>
          <div className="mt-2 flex flex-wrap gap-x-6">
            <TextButton onClick={() => act("ask_client")} disabled={busy}>
              Ask the client
            </TextButton>
            <TextButton onClick={() => act("dont_know")} disabled={busy}>
              I don&apos;t know
            </TextButton>
            <TextButton onClick={() => act("skip")} disabled={busy}>
              Skip
            </TextButton>
          </div>
          {warning && <p className="mt-3 font-medium">You have answered many questions. You can stop at any time.</p>}
          <ErrorNote error={error} />
          <div className="border-line mt-3 border-t pt-4">
            <div className="flex flex-wrap gap-2">
              {process.env.NEXT_PUBLIC_JUDGE_MODE !== "true" && (
                <Button variant="outline" className="flex-1" onClick={onAuto} disabled={busy}>
                  Use suggestions for the rest
                </Button>
              )}
              <Button variant="ghost" onClick={() => act("stop")} disabled={busy}>
                Stop the grill
              </Button>
            </div>
            <div className="mt-2">
              <Toggle
                label="I can approve this for the client"
                hint="Your answers are never recorded as the client's. If this is off, the client confirms them."
                checked={authority}
                onChange={(e) => onAuthority(e.target.checked)}
              />
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function TextButton(props: ComponentProps<"button">) {
  return (
    <button
      type="button"
      className="min-h-11 font-medium underline decoration-1 underline-offset-[5px] disabled:opacity-55"
      {...props}
    />
  );
}
