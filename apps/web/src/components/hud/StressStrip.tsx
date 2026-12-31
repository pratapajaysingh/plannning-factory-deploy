"use client";

import { ShieldCheck, ShieldQuestion } from "lucide-react";
import { cn } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";
import { STRESS } from "./RunOptions";

/** Shows which planted mistakes were caught, using the real retry events of this run. */
export function StressStrip({ inject, floating }: { inject: string[]; floating: boolean }) {
  const events = useRunStore((s) => s.events);
  const done = useRunStore((s) => s.view.status === "completed");
  const tests = STRESS.filter((s) => inject.includes(s.id));
  if (!tests.length) return null;
  return (
    <ul
      aria-label="Stress test"
      className={cn(
        "bg-card flex flex-wrap gap-x-8 gap-y-3 px-4 py-3",
        floating &&
          "min-[900px]:shadow-soft min-[900px]:absolute min-[900px]:border-line min-[900px]:top-5 min-[900px]:left-5 min-[900px]:z-10 min-[900px]:border min-[900px]:flex-col min-[900px]:rounded-xl",
      )}
      aria-live="polite"
    >
      {tests.map((t) => {
        const hit = events.find((e) => e.type === "loop.retry" && e.loop === t.loop);
        const Icon = hit ? ShieldCheck : ShieldQuestion;
        return (
          <li key={t.id} className="flex max-w-xl items-start gap-2">
            <Icon
              aria-hidden
              className={hit ? "text-ok mt-0.5 size-5 shrink-0" : "text-muted mt-0.5 size-5 shrink-0"}
            />
            <span>
              <strong className="font-medium">
                {t.label}: {hit ? "caught" : done ? "not tested in this run" : "planted, not caught yet"}
              </strong>
              {hit && (
                <span className={cn("text-muted block text-sm", floating && "min-[900px]:hidden")}>
                  {String(hit.reason ?? "")}
                </span>
              )}
            </span>
          </li>
        );
      })}
    </ul>
  );
}
