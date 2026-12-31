"use client";

import { useEffect, useId, useState } from "react";

const clean = (s: string): string =>
  s
    .slice(0, 300)
    .replace(/[\r\n%&]/g, " ")
    .replace(/["<>{}[\]()#;]/g, " ")
    .trim();

/** Mermaid flow, with a numbered list as the text version. */
export function FlowDiagram({ steps }: { steps: string[] }) {
  const id = useId().replace(/\W/g, "");
  const [svg, setSvg] = useState("");
  useEffect(() => {
    let cancelled = false;
    const chart = `flowchart LR\n${steps.map((s, i) => `s${i}["${clean(s)}"]`).join(" --> ")}`;
    import("mermaid")
      .then(async ({ default: mermaid }) => {
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: "strict",
          theme: "base",
          themeVariables: { primaryColor: "#0F3733", primaryBorderColor: "#2AA198", primaryTextColor: "#EEF3F7", lineColor: "#A9B6C2", fontFamily: "Geist Variable, sans-serif" },
        }); // prettier-ignore
        const out = await mermaid.render(`flow${id}`, chart);
        if (!cancelled) setSvg(out.svg);
      })
      .catch(() => undefined); // the list below still shows every step
    return () => {
      cancelled = true;
    };
  }, [id, steps]);
  return (
    <>
      {svg && <div aria-hidden className="overflow-x-auto [&_svg]:mx-auto" dangerouslySetInnerHTML={{ __html: svg }} />}
      <ol className={svg ? "sr-only" : "list-decimal pl-5"}>
        {steps.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ol>
    </>
  );
}
