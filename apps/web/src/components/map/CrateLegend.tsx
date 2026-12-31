"use client";

import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { STATUS, STATUS_KEYS, type Status } from "@/lib/status";
import { cn } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";
import { Crate } from "./Crate";

export function CrateLegend({ onPick }: { onPick: (status: Status) => void }) {
  const crates = useRunStore((s) => s.view.crates);
  const [open, setOpen] = useState(false);
  const counts = new Map<Status, number>();
  for (const c of Object.values(crates)) counts.set(c.status, (counts.get(c.status) ?? 0) + 1);
  const total = Object.keys(crates).length;

  return (
    <div className={cn("border-line bg-card shadow-soft rounded-xl border text-sm", open ? "w-56" : "w-36")}>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        className="flex min-h-10 w-full items-center justify-between px-3 font-medium"
      >
        Crates: {total}
        <ChevronDown aria-hidden className={cn("size-4 transition-transform", !open && "rotate-180")} />
      </button>
      {open && (
        <ul className="border-line border-t p-1">
          {STATUS_KEYS.map((key) => (
            <li key={key}>
              <button
                type="button"
                title={`${STATUS[key].hint}. Show these items.`}
                onClick={() => onPick(key)}
                className="flex w-full items-center gap-2 rounded-md px-2 py-1 text-left hover:bg-soft"
              >
                <svg viewBox="-10 -10 20 20" className="size-5" aria-hidden>
                  <Crate status={key} />
                </svg>
                <span className="flex-1">{STATUS[key].label}</span>
                <span className="tabular-nums">{counts.get(key) ?? 0}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
