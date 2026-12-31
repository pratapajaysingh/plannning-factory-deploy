"use client";

import { motion, useReducedMotion } from "framer-motion";
import { useEffect, useRef, useState } from "react";
import { cratesAt, SHELF } from "@/lib/hotspots";
import { type Status, STATUS_KEYS } from "@/lib/status";
import type { CrateView } from "@/store/reducer";
import { useRunStore } from "@/store/useRunStore";
import { Crate } from "./Crate";

interface Flight {
  key: string;
  status: Status;
  from: number;
  to: number;
  count: number;
  back: boolean;
  ids: string[];
}

const FLIGHT_SECONDS = 0.85;
const MAX_STACKS = 5;

/** Crates that leave together with the same status travel as one crate with a counter. */
export function groupFlights(crates: CrateView[], after: number): Flight[] {
  const groups = new Map<string, Flight>();
  for (const c of crates) {
    if (c.movedBy <= after || c.from === c.at) continue;
    const key = `${c.from}-${c.at}-${c.status}`;
    const flight = groups.get(key) ?? { key: `${key}-${c.movedBy}`, status: c.status, from: c.from, to: c.at, count: 0, back: c.back, ids: [] }; // prettier-ignore
    flight.count++;
    flight.ids.push(c.id);
    groups.set(key, flight);
  }
  return [...groups.values()];
}

export function stacksAt(crates: CrateView[], station: number): { status: Status; count: number; newest: number }[] {
  const here = crates.filter((c) => c.at === station);
  return STATUS_KEYS.map((status) => {
    const same = here.filter((c) => c.status === status);
    return { status, count: same.length, newest: Math.max(0, ...same.map((c) => c.createdAt)) };
  })
    .filter((s) => s.count > 0)
    .slice(0, MAX_STACKS);
}

function Counter({ count }: { count: number }) {
  if (count < 2) return null;
  const w = count > 9 ? 14 : 10;
  return (
    <g transform="translate(6 -9)">
      <rect x={-w / 2} y={-6} width={w} height={11} rx={5.5} fill="#1f2f3f" />
      <text y={2.6} textAnchor="middle" fill="#fff" fontSize={8.4} fontWeight={700}>
        {count}
      </text>
    </g>
  );
}

export function CratesLayer() {
  const crateMap = useRunStore((s) => s.view.crates);
  const lastId = useRunStore((s) => s.view.lastId);
  const live = useRunStore((s) => s.live);
  const still = useReducedMotion();
  const [flights, setFlights] = useState<Flight[]>([]);
  const seen = useRef(0);

  // Trips are a visual echo of crate.moved events. The store already has the final position.
  useEffect(() => {
    const started = groupFlights(Object.values(useRunStore.getState().view.crates), seen.current);
    seen.current = lastId;
    if (!live || still || !started.length) return;
    setFlights((f) => [...f, ...started]);
    const keys = new Set(started.map((f) => f.key));
    setTimeout(() => setFlights((f) => f.filter((x) => !keys.has(x.key))), FLIGHT_SECONDS * 1000);
  }, [lastId, live, still]);

  const flying = new Set(flights.flatMap((f) => f.ids));
  const resting = Object.values(crateMap).filter((c) => !flying.has(c.id));
  const stations = [...new Set(resting.map((c) => c.at))];
  const shelf = stations.includes(0) || flights.some((f) => f.to === 0);

  return (
    <svg aria-hidden viewBox="0 0 1280 720" className="pointer-events-none absolute inset-0 size-full overflow-visible">
      {shelf && (
        <g transform={`translate(${SHELF.x} ${SHELF.y})`}>
          <path
            d="M-46 6 L18 -26 L82 6 L18 38 Z"
            fill="#1E2B37"
            stroke="#6D7F90"
            strokeWidth={1.5}
            strokeDasharray="5 4"
          />
          <text x={18} y={54} textAnchor="middle" fontSize={11} fontWeight={600} fill="#A9B6C2">
            Reference only
          </text>
        </g>
      )}
      {stations.map((station) => {
        const at = cratesAt(station);
        return stacksAt(resting, station).map((stack, i) => (
          <motion.g
            key={`${station}-${stack.status}`}
            data-crates={`${station}:${stack.status}:${stack.count}`}
            initial={live && !still ? { scale: 0, x: at.x + i * 19, y: at.y + (i % 2) * 7 } : false}
            animate={{ scale: 1, x: at.x + i * 19, y: at.y + (i % 2) * 7 }}
            transition={{ duration: 0.3, ease: "easeOut" }}
          >
            <Crate status={stack.status} />
            <Counter count={stack.count} />
          </motion.g>
        ));
      })}
      {flights.map((f) => {
        const a = cratesAt(f.from);
        const b = cratesAt(f.to);
        const lift = Math.min(90, 30 + Math.hypot(a.x - b.x, a.y - b.y) / 6);
        const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 - lift };
        return (
          <g key={f.key}>
            {f.back && (
              <motion.path
                d={`M${a.x} ${a.y} Q${mid.x} ${mid.y - lift} ${b.x} ${b.y}`}
                fill="none"
                stroke="#E8751A"
                strokeWidth={3}
                strokeLinecap="round"
                strokeDasharray="2 8"
                initial={{ opacity: 0.9 }}
                animate={{ opacity: 0 }}
                transition={{ duration: FLIGHT_SECONDS, ease: "easeIn" }}
              />
            )}
            <motion.g
              initial={{ x: a.x, y: a.y }}
              animate={{ x: [a.x, mid.x, b.x], y: [a.y, mid.y, b.y] }}
              transition={{ duration: FLIGHT_SECONDS - 0.05, ease: "easeInOut" }}
            >
              <Crate status={f.status} size={18} />
              <Counter count={f.count} />
            </motion.g>
          </g>
        );
      })}
    </svg>
  );
}
