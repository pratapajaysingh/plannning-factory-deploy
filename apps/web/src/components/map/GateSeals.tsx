"use client";

import { cq, GATES, type GateId, left, top } from "@/lib/hotspots";
import { cn } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";

/** The gold APPROVE seals. The image has two of them; the other gates get the same seal, smaller. */
export function GateSeals({ onOpen }: { onOpen: (gate: GateId) => void }) {
  const gate = useRunStore((s) => s.view.gate);
  const resolved = useRunStore((s) => s.view.resolvedGates);
  return GATES.map((g) => {
    const open = gate?.name === g.id;
    const done = resolved.includes(g.id) && !open;
    const status = open ? "waiting for you" : done ? "answered" : "not open yet";
    return (
      <button
        key={g.id}
        type="button"
        data-gate={g.id}
        data-open={open}
        aria-label={`${g.label}, ${status}`}
        onClick={() => onOpen(g.id)}
        className="absolute -translate-x-1/2 -translate-y-1/2"
        style={{ left: left(g.x), top: top(g.y), width: cq(g.size), minWidth: 24 }}
      >
        <svg viewBox="-24 -20 48 54" className="block w-full overflow-visible" aria-hidden>
          {open && <circle className="ring-pulse" r={24} fill="#FFD95A" opacity={0.55} />}
          <path d="M-9 8 L-12 29 L-6 26 L-2 32 L0 14 L2 32 L6 26 L12 29 L9 8Z" fill="#B5651D" stroke="#5a320c" />
          <path d={ROSETTE} fill={open || done ? "#F2B62B" : "#D9A941"} stroke="#6b430c" strokeWidth={1.4} />
          <circle r={10.5} fill="#FFD766" stroke="#A8690F" strokeWidth={1.2} />
          <path
            d="M-5 0 L-1.4 4 L5.6 -4"
            fill="none"
            stroke="#8A4F08"
            strokeWidth={2.8}
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <g className={cn(!open && !done && "opacity-95")}>
            <rect x={-23} y={14} width={46} height={11.5} rx={3} fill="#4A2A08" />
            <text y={22.8} textAnchor="middle" fontSize={8.6} fontWeight={800} fill="#FFE08A" letterSpacing={0.2}>
              {done ? "APPROVED" : "APPROVE"}
            </text>
          </g>
        </svg>
      </button>
    );
  });
}

const ROSETTE = `${Array.from({ length: 32 }, (_, i) => {
  const a = (i / 32) * Math.PI * 2;
  const r = i % 2 ? 14.2 : 16.8;
  return `${i ? "L" : "M"}${(Math.cos(a) * r).toFixed(2)} ${(Math.sin(a) * r).toFixed(2)}`;
}).join(" ")}Z`;
