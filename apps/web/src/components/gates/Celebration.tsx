"use client";

import { motion, useReducedMotion } from "framer-motion";
import { useEffect, useState } from "react";
import { useRunStore } from "@/store/useRunStore";

const COLORS = ["#E2B33C", "#3F6EB5", "#2A9D8F", "#D9534F", "#6BAA4F"];

/** Confetti when the baseline is approved. Never shown on replayed history or with reduced motion. */
export function Celebration() {
  const approved = useRunStore((s) => s.view.resolvedGates.includes("gate3"));
  const live = useRunStore((s) => s.live);
  const still = useReducedMotion();
  const [shown, setShown] = useState(false);
  const [before, setBefore] = useState(approved);

  if (approved !== before) {
    setBefore(approved);
    if (approved && live && !still) setShown(true);
  }
  useEffect(() => {
    if (!shown) return;
    const t = setTimeout(() => setShown(false), 3600);
    return () => clearTimeout(t);
  }, [shown]);

  if (!shown) return null;
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-50 overflow-hidden">
      {Array.from({ length: 44 }, (_, i) => (
        <motion.span
          key={i}
          className="absolute top-0 h-3.5 w-2 rounded-[2px]"
          style={{ left: `${(i * 37) % 100}%`, background: COLORS[i % COLORS.length] }}
          initial={{ y: "-5vh", rotate: 0, opacity: 1 }}
          animate={{ y: "105vh", rotate: 240 + ((i * 53) % 300), opacity: [1, 1, 0.8] }}
          transition={{ duration: 2.2 + ((i * 7) % 12) / 10, delay: ((i * 13) % 10) / 20, ease: "linear" }}
        />
      ))}
    </div>
  );
}
