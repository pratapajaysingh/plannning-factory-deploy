"use client";

import { useRunStore } from "@/store/useRunStore";

export function ProgressBar({ height }: { height: string }) {
  const pct = useRunStore((s) => s.view.pct);
  return (
    <div
      role="progressbar"
      aria-label="Project progress"
      aria-valuenow={pct}
      aria-valuemin={0}
      aria-valuemax={100}
      className="overflow-hidden rounded-full bg-[#172a3b]"
      style={{ height }}
    >
      <div
        className="h-full origin-left rounded-full bg-[#5cc46a] transition-transform duration-700 ease-out"
        style={{ transform: `translateX(${pct - 100}%)` }}
      />
    </div>
  );
}
