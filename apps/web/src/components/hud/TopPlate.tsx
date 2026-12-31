"use client";

import { useRunStore } from "@/store/useRunStore";
import { ProgressBar } from "./ProgressBar";
import { Stars } from "./Stars";

/** The navy title plate hanging from the top, with the same content as in the reference image. */
export function TopPlate() {
  const pct = useRunStore((s) => s.view.pct);
  return (
    <div className="bg-hud pointer-events-auto flex h-14 items-center gap-6 rounded-b-2xl px-6 text-white">
      <p className="text-lg font-semibold tracking-[-0.01em] whitespace-nowrap max-[1199px]:hidden">Planning Factory</p>
      <Stars size="26px" gap="3px" />
      <div className="w-40">
        <p className="mb-1.5 flex justify-between text-sm leading-none text-[#e3ebf1]">
          Project Progress <span className="tabular-nums">{pct}%</span>
        </p>
        <ProgressBar height="8px" />
      </div>
    </div>
  );
}
