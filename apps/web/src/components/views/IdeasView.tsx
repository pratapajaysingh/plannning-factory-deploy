"use client";

import { Checks, Empty, Heading } from "@/components/ui/bits";
import type { FactoryState, Idea } from "@/lib/types";
import { Swatches } from "./ResearchView";

const BUCKETS: { key: Idea["bucket"]; title: string; note: string }[] = [
  { key: "differentiate", title: "Differentiate", note: "None of the products we studied has this" },
  { key: "improve", title: "Improve", note: "A known feature, done better" },
  { key: "adopt", title: "Adopt", note: "People expect it" },
  { key: "avoid", title: "Avoid", note: "Leave this out on purpose" },
];
const STATUS_TEXT: Record<string, string> = {
  accepted: "Accepted by the client",
  deferred: "Deferred by the client",
  rejected: "Rejected",
  blocked: "Removed by the Originality Guard",
};

export function IdeasView({ state }: { state: FactoryState | undefined }) {
  const inn = state?.innovation;
  if (inn?.originality_report && !inn.ideas.length)
    return <Empty title="No new ideas to suggest">The brief contains the requested scope.</Empty>;
  if (!inn?.ideas.length)
    return (
      <Empty title="No ideas yet">
        {state?.research.route === "skip"
          ? "Research was skipped for this run, so no ideas were made."
          : "The Idea Studio starts after the research."}
      </Empty>
    );
  const suggestions = inn.ideas.filter((i) => i.status === "suggested" && i.release !== "Cut" && i.bucket !== "avoid");
  const hero = suggestions.find((i) => i.hero);
  const report = inn.originality_report;
  return (
    <div className="space-y-10">
      <p className="rounded-xl bg-[#33224a] px-4 py-3 font-medium text-[#d6bdf5]">
        {suggestions.length
          ? "Suggestions only. An idea enters the scope when the client accepts it."
          : "No new ideas to suggest."}
        {state?.meta.llm_mode === "mock" && " These are sample ideas from demo mode."}
      </p>
      {hero && (
        <section className="max-w-3xl">
          <p className="text-muted">Strongest idea</p>
          <h2 className="mt-1 text-4xl leading-tight font-medium tracking-[-0.035em] text-balance">{hero.title}</h2>
          <p className="mt-2 max-w-[60ch] text-lg">{hero.description}</p>
        </section>
      )}
      <div className="grid gap-x-10 gap-y-10 md:grid-cols-2">
        {BUCKETS.map((b) => {
          const ideas = inn.ideas.filter((i) => i.bucket === b.key);
          return (
            <section key={b.key}>
              <Heading note={b.note}>{b.title}</Heading>
              {ideas.length === 0 && <p className="text-muted">Nothing here.</p>}
              <ul className="divide-line border-line divide-y border-y">
                {ideas.map((i) => (
                  <li key={i.id} className="py-4">
                    <div className="flex items-baseline justify-between gap-3">
                      <h3 className="font-medium">{i.title}</h3>
                      <span className="shrink-0 text-sm font-medium">{i.release}</span>
                    </div>
                    <p className="mt-0.5">{i.description}</p>
                    <p className="text-muted mt-1.5 text-sm">
                      Value {i.value}/5, effort {i.effort}/5, fit {i.fit}/5. {i.reason}
                    </p>
                    {STATUS_TEXT[i.status] && <p className="mt-1 text-sm font-medium">{STATUS_TEXT[i.status]}</p>}
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
      <section>
        <Heading>Design directions</Heading>
        <div className="grid gap-6 sm:grid-cols-3">
          {inn.design_directions.map((d) => (
            <div key={d.name}>
              <Swatches colors={d.palette} />
              <h3 className="mt-2 font-medium">{d.name}</h3>
              <p>{d.mood}</p>
            </div>
          ))}
        </div>
      </section>
      {report && (
        <section>
          <Heading note="Measured by code, not by opinion">Originality report</Heading>
          <Checks
            checks={[
              {
                id: "text",
                label: `Closest wording match: ${Math.round(Math.max(0, ...report.text.map((t) => t.similarity)) * 100)}% (limit ${Math.round((report.limits.text_similarity_max ?? 0) * 100)}%)`,
                passed: report.text.every((t) => t.similarity <= (report.limits.text_similarity_max ?? 0)),
                detail: "",
              },
              ...report.palettes.map((p) => ({
                id: p.direction,
                label: `${p.direction}: color distance ${p.delta_e} (at least ${report.limits.palette_delta_e_min})`,
                passed: p.delta_e >= (report.limits.palette_delta_e_min ?? 0),
                detail: "",
              })),
              {
                id: "share",
                label: `Common features adopted: ${Math.round(report.adopt_share * 100)}% of ideas (limit ${Math.round((report.limits.adopt_share_max ?? 0) * 100)}%)`,
                passed: report.adopt_share <= (report.limits.adopt_share_max ?? 0),
                detail: "",
              },
            ]}
          />
        </section>
      )}
    </div>
  );
}
