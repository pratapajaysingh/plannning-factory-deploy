"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Empty } from "@/components/ui/bits";
import { Button } from "@/components/ui/button";
import { Choice, ErrorNote, Field, inputClass, Toggle } from "@/components/ui/form";
import { api, type Packet } from "@/lib/api";

type Decision = "accept" | "defer" | "reject";

/** `embedded` is the same form inside the project page, where the page title is already shown. */
export function ClientForm({ token, embedded = false }: { token: string; embedded?: boolean }) {
  const packet = useQuery({
    queryKey: ["client", token],
    queryFn: () => api.packet(token),
    refetchInterval: (q) => (q.state.data?.open ? false : 5000),
  });
  const [sent, setSent] = useState(false);
  if (sent)
    return (
      <Empty title="Thank you. Your answers were sent.">
        You can close this page. The team will contact you if anything is still open.
      </Empty>
    );
  if (packet.error) return <Empty title="This link does not work">Ask the person who sent it for a new one.</Empty>;
  if (!packet.data)
    return (
      <p className="text-muted" aria-busy>
        Loading the questions…
      </p>
    );
  if (!packet.data.open)
    return (
      <Empty title={packet.data.answered ? "You have answered everything" : "The questions are not ready yet"}>
        {packet.data.answered
          ? "There is nothing left to do here."
          : "This page updates by itself when they are ready."}
      </Empty>
    );
  return (
    <Questions
      key={packet.data.round}
      token={token}
      packet={packet.data}
      embedded={embedded}
      onSent={() => setSent(true)}
    />
  );
}

function Questions({
  token,
  packet,
  embedded,
  onSent,
}: {
  token: string;
  packet: Packet;
  embedded: boolean;
  onSent: () => void;
}) {
  const Title = embedded ? "h3" : "h2";
  const [picked, setPicked] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [ideas, setIdeas] = useState<Record<string, Decision>>({});
  const [name, setName] = useState("");
  const [scope, setScope] = useState(false);
  const answerTo = (id: string): string => [picked[id], notes[id]?.trim()].filter(Boolean).join(". ");
  const answers = packet.questions.map((q) => ({ question_id: q.id, answer: answerTo(q.id) })).filter((a) => a.answer);
  const missing = packet.questions.length - answers.length;

  // A long form on a phone: warn before a stray tap throws the answers away.
  const dirty = answers.length > 0 || Object.keys(ideas).length > 0;
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent): void => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const send = useMutation({
    mutationFn: () =>
      api.sendAnswers(token, {
        round: packet.round,
        respondent: name.trim() || "Client",
        answers,
        idea_decisions: Object.entries(ideas).map(([idea_id, decision]) => ({ idea_id, decision })),
        scope_changed: scope,
      }),
    onSuccess: onSent,
  });

  return (
    <form
      className={embedded ? "space-y-6" : "space-y-10"}
      onSubmit={(e) => {
        e.preventDefault();
        send.mutate();
      }}
    >
      <header className={embedded ? "hidden" : undefined}>
        <h1 className="text-3xl leading-tight font-medium tracking-[-0.02em] text-balance">{packet.title}</h1>
        <p className="mt-3 text-lg">{packet.summary}</p>
        {packet.confirmed.length > 0 && (
          <details className="mt-4">
            <summary className="font-medium">What we have understood so far</summary>
            <ul className="mt-2 list-disc space-y-1 pl-5">
              {packet.confirmed.map((c) => (
                <li key={c}>{c}</li>
              ))}
            </ul>
          </details>
        )}
      </header>
      <ol className="divide-line border-line divide-y border-y">
        {packet.questions.map((q, i) => (
          <li key={q.id} className={embedded ? "space-y-3 py-4" : "space-y-3 py-7"}>
            <div>
              <Title className="text-lg leading-snug font-medium">
                {i + 1}. {q.text}
              </Title>
              <p className="text-muted mt-1">{q.why}</p>
            </div>
            {q.options.length > 0 && (
              <Choice
                hideLegend
                legend={q.text}
                value={picked[q.id] ?? ""}
                onChange={(v) => setPicked({ ...picked, [q.id]: v })}
                options={q.options.map((o) => ({ value: o, label: o }))}
              />
            )}
            <Field label={q.options.length ? "Or in your own words" : "Your answer"}>
              {(p) => (
                <textarea
                  {...p}
                  rows={2}
                  className={inputClass}
                  value={notes[q.id] ?? ""}
                  onChange={(e) => setNotes({ ...notes, [q.id]: e.target.value })}
                />
              )}
            </Field>
          </li>
        ))}
      </ol>
      {packet.ideas.length > 0 && (
        <section>
          <Title className="text-2xl font-medium">Ideas from us</Title>
          <p className="text-muted mt-1">
            You did not ask for these. Anything you leave unanswered stays out of the project.
          </p>
          <ul className="divide-line border-line mt-4 divide-y border-y">
            {packet.ideas.map((idea) => (
              <li key={idea.id} className="space-y-3 py-5">
                <div>
                  <h3 className="text-lg font-medium">{idea.title}</h3>
                  <p>{idea.description}</p>
                </div>
                <Choice<Decision>
                  hideLegend
                  legend={`Decision for ${idea.title}`}
                  value={ideas[idea.id] ?? ""}
                  onChange={(v) => setIdeas({ ...ideas, [idea.id]: v })}
                  options={[
                    { value: "accept", label: "Accept" },
                    { value: "defer", label: "Later" },
                    { value: "reject", label: "Reject" },
                  ]}
                />
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="space-y-4">
        <Field label="Your name">
          {(p) => (
            <input
              {...p}
              className={inputClass}
              autoComplete="name"
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          )}
        </Field>
        <Toggle
          label="My answers change what the project is about"
          hint="We will check the plan again."
          checked={scope}
          onChange={(e) => setScope(e.target.checked)}
        />
        <ErrorNote error={send.error} />
        <Button
          type="submit"
          className="min-h-12 w-full text-base sm:w-auto sm:px-8"
          disabled={send.isPending || answers.length === 0}
        >
          Send my answers
        </Button>
        <p className="text-muted" role="status">
          {missing > 0 && `${missing} of ${packet.questions.length} questions have no answer yet. You can still send.`}
        </p>
      </section>
    </form>
  );
}
