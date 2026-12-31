"use client";

import { Empty, Heading } from "@/components/ui/bits";
import type { FactoryState, Project } from "@/lib/types";

const ACTION: Record<string, string> = {
  dont_know: "You did not know. The suggestion was kept as an assumption.",
  ask_client: "Passed on to the client.",
  skip: "Skipped.",
};
const DECISION: Record<string, string> = { accepted: "accepted", deferred: "deferred", rejected: "rejected" };

export function QuestionsView({ state, project }: { state: FactoryState | undefined; project: Project }) {
  if (!state?.grill.log.length && !state?.questions.length)
    return <Empty title="No questions yet">Questions appear here once the Griller starts.</Empty>;
  const decided = state.innovation.ideas.filter((i) => DECISION[i.status]);
  return (
    <div className="grid items-start gap-12 lg:grid-cols-2">
      <section>
        <Heading note="Your own answers. They are never shown as the client's words.">Grill log</Heading>
        <ol className="divide-line border-line divide-y border-y">
          {state.grill.log.map((e) => (
            <li key={e.qid} className="py-4">
              <p className="font-medium">{e.question}</p>
              <p className="mt-1">{e.answer ?? ACTION[e.action]}</p>
            </li>
          ))}
        </ol>
      </section>
      <section className="space-y-10">
        {state.questions.length > 0 && (
          <div>
            <Heading note="Three to seven, most important first.">Questions for the client</Heading>
            <ol className="list-decimal space-y-3 pl-5">
              {state.questions.map((q) => (
                <li key={q.id}>
                  <p className="font-medium">{q.text}</p>
                  <p className="text-muted">{q.why}</p>
                </li>
              ))}
            </ol>
            <a
              href={`/client/${project.client_token}`}
              target="_blank"
              rel="noreferrer"
              className="mt-4 inline-block font-medium underline underline-offset-4"
            >
              Open the client page
            </a>
          </div>
        )}
        {state.client_rounds.map((r) => (
          <div key={r.round}>
            <Heading note={`From ${r.respondent}, word for word.`}>Client answers, round {r.round}</Heading>
            <ol className="divide-line border-line divide-y border-y">
              {r.questions.map((q) => (
                <li key={q.id} className="py-3">
                  <p className="font-medium">{q.text}</p>
                  <p className="mt-1">{r.answers.find((a) => a.question_id === q.id)?.answer || "No answer."}</p>
                </li>
              ))}
            </ol>
          </div>
        ))}
        {decided.length > 0 && (
          <div>
            <Heading>Decisions on our ideas</Heading>
            <ul className="space-y-1">
              {decided.map((i) => (
                <li key={i.id}>
                  <strong className="font-medium">{i.title}</strong>: {DECISION[i.status]}
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </div>
  );
}
