"use client";

import { Check, Minus } from "lucide-react";
import { Empty, Heading } from "@/components/ui/bits";
import { API } from "@/lib/api";
import type { FactoryState } from "@/lib/types";
import { FlowDiagram } from "./FlowDiagram";

export function Swatches({ colors }: { colors: string[] }) {
  return (
    <ul className="flex gap-1.5">
      {colors.map((c) => (
        <li key={c} title={c} className="size-8 rounded-md border border-white/25" style={{ background: c }}>
          <span className="sr-only">{c}</span>
        </li>
      ))}
    </ul>
  );
}

export function ResearchView({ projectId, state }: { projectId: string; state: FactoryState | undefined }) {
  const r = state?.research;
  if (!r || r.route === null)
    return <Empty title="No research yet">The Router decides whether research is useful for this request.</Empty>;
  if (r.route === "skip")
    return <Empty title="Research was skipped">{r.reason} The brief makes no claims about the market.</Empty>;
  if (r.reason === "No comparable product found.") return <Empty title={r.reason}>No products were studied.</Empty>;
  const studied = r.competitors.filter((c) => c.access !== "blocked" && c.features);
  const s = r.synthesis;
  return (
    <div className="space-y-10">
      <p className="rounded-xl bg-[#0f3733] px-4 py-3 font-medium text-[#8fe0d6]">
        Reference only, not requirements.
        {state.meta.llm_mode === "mock" && " This is sample data. These products are not real."}
        {r.stale && " The scope changed after this research, so it is out of date."}
      </p>
      {r.queries.length > 0 && (
        <section>
          <Heading note="Client names, contact details and amounts are removed before a search.">
            Search queries
          </Heading>
          <ul className="list-disc pl-5">
            {r.queries.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </section>
      )}
      {s && (
        <section>
          <Heading note={s.summary}>Feature comparison</Heading>
          <div
            className="border-line overflow-x-auto border-y"
            tabIndex={0}
            role="region"
            aria-label="Feature comparison table"
          >
            <table className="w-full min-w-[46rem] text-left">
              <thead className="border-line border-b">
                <tr>
                  <th className="p-3">Feature</th>
                  {studied.map((c) => (
                    <th key={c.name} className="p-3 align-bottom text-sm">
                      {c.name}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {s.matrix.map((m) => (
                  <tr key={m.feature} className="border-b border-line last:border-0">
                    <th scope="row" className="p-3 font-normal">
                      {m.feature}
                      {s.table_stakes.includes(m.feature) && (
                        <span className="ml-2 text-sm font-medium text-[#8fe0d6]">Standard</span>
                      )}
                    </th>
                    {studied.map((c) => (
                      <td key={c.name} className="p-3">
                        {m.products.includes(c.name) ? (
                          <Check aria-label="Yes" className="text-ok size-5" />
                        ) : (
                          <Minus aria-label="Not found" className="size-5 text-control" />
                        )}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
      {s && s.flow.length > 0 && (
        <section>
          <Heading note={s.flow_basis === "observed" ? "Observed on the pages" : "Partly inferred, not fully observed"}>
            Typical user flow
          </Heading>
          <div className="border-line border-y py-4">
            <FlowDiagram steps={s.flow} />
          </div>
        </section>
      )}
      <section>
        <Heading>Selected products ({studied.length} reviewed)</Heading>
        <div className="grid gap-x-14 gap-y-8 md:grid-cols-2">
          {r.competitors.map((c) => (
            <article key={c.url} className="border-line space-y-3 border-t pt-5">
              <h3 className="text-lg font-medium">{c.name}</h3>
              <p>{c.fit_reason || c.one_liner}</p>
              {c.access === "blocked" && (
                <p className="font-medium text-[#ffc08a]">Not reviewed. {c.error || "Page unavailable."}</p>
              )}
              {c.screenshot && (
                // eslint-disable-next-line @next/next/no-img-element -- served by the API
                <img
                  src={`${API}/api/projects/${projectId}/screenshots/${c.screenshot}`}
                  alt={`Screenshot of ${c.name}`}
                  className="rounded-lg border"
                  loading="lazy"
                  width={1280}
                  height={800}
                />
              )}
              {c.palette && c.palette.length > 0 && <Swatches colors={c.palette} />}
              {c.complaints && c.complaints.length > 0 && (
                <div>
                  <h4 className="font-medium">Complaints</h4>
                  <ul className="list-disc pl-5">
                    {c.complaints.map((x) => (
                      <li key={x}>{x}</li>
                    ))}
                  </ul>
                </div>
              )}
              <a
                href={c.url}
                target="_blank"
                rel="noreferrer nofollow"
                className="inline-block break-all underline underline-offset-4"
              >
                {c.url}
              </a>
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
