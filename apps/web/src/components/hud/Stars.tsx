"use client";

import { motion, useReducedMotion } from "framer-motion";
import { Check, Minus } from "lucide-react";
import { Tooltip } from "radix-ui";
import { cn } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";

const PATH = "M12 1.6 15.2 8.4 22.6 9.3 17.1 14.4 18.6 21.7 12 18.1 5.4 21.7 6.9 14.4 1.4 9.3 8.8 8.4Z";

/** Five stars, one per quality rule. Hover or focus to see which rules are met. */
export function Stars({ size, gap }: { size: string; gap: string }) {
  const stars = useRunStore((s) => s.view.stars);
  const breakdown = useRunStore((s) => s.view.breakdown);
  const live = useRunStore((s) => s.live);
  const still = useReducedMotion();
  return (
    <Tooltip.Provider delayDuration={150}>
      <Tooltip.Root>
        <Tooltip.Trigger asChild>
          <button type="button" className="flex items-center" style={{ gap }} aria-label={`${stars} of 5 stars earned`}>
            {[1, 2, 3, 4, 5].map((n) => {
              const on = n <= stars;
              return (
                <motion.svg
                  key={`${n}-${on}`}
                  viewBox="0 0 24 24"
                  aria-hidden
                  style={{ width: size, height: size }}
                  initial={on && live && !still ? { scale: 0.3, rotate: -40 } : false}
                  animate={{ scale: 1, rotate: 0 }}
                  transition={{ duration: 0.5, ease: "easeOut" }}
                >
                  <path
                    d={PATH}
                    fill={on ? "#F8BE2C" : "#1d3246"}
                    stroke={on ? "#5E3B08" : "#7f97ab"}
                    strokeWidth={1.3}
                    strokeLinejoin="round"
                  />
                  {on && <path d="M12 3.6 14.4 9 12 11 9.4 9Z M4 10 9 9.6 8 12.6Z" fill="#FFE08A" />}
                </motion.svg>
              );
            })}
          </button>
        </Tooltip.Trigger>
        <Tooltip.Portal>
          <Tooltip.Content
            sideOffset={8}
            className="border-line bg-card text-ink shadow-soft z-50 w-80 rounded-xl border p-3 text-sm"
          >
            <p className="mb-2 font-medium">{stars} of 5 stars</p>
            {breakdown.length === 0 && <p>Stars appear as the factory proves each quality rule.</p>}
            <ul className="space-y-1.5">
              {breakdown.map((b) => (
                <li key={b.key} className="flex gap-2">
                  {b.earned ? (
                    <Check aria-label="Earned" className="text-ok mt-0.5 size-4 shrink-0" />
                  ) : (
                    <Minus aria-label="Not yet" className="text-muted mt-0.5 size-4 shrink-0" />
                  )}
                  <span className={cn(!b.earned && "text-muted")}>{b.label}</span>
                </li>
              ))}
            </ul>
          </Tooltip.Content>
        </Tooltip.Portal>
      </Tooltip.Root>
    </Tooltip.Provider>
  );
}
