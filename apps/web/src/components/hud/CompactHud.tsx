"use client";

import { useRunStore } from "@/store/useRunStore";
import { ProgressBar } from "./ProgressBar";
import { QuestCard } from "./QuestCard";
import { Stars } from "./Stars";

/** The title plate and quest card for small screens and list mode, at a readable size. */
export function CompactHud() {
  const pct = useRunStore((s) => s.view.pct);
  return (
    <div className="bg-hud grid gap-x-6 px-4 py-3 text-white sm:grid-cols-[1fr_auto] sm:items-center">
      <div className="space-y-2">
        <div className="flex items-center justify-between gap-3">
          <Stars size="26px" gap="2px" />
          <span className="text-sm tabular-nums">Project Progress {pct}%</span>
        </div>
        <ProgressBar height="10px" />
      </div>
      <div className="max-sm:mt-2">
        <QuestCard onMap={false} />
      </div>
    </div>
  );
}
