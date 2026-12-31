"use client";

import { type MouseEvent, useState } from "react";
import { GATES, HOTSPOTS, REF } from "@/lib/hotspots";
import { points, ROOMS } from "@/lib/rooms";

/** ?debug=hotspots: outlines every anchor. Click anywhere to copy its coordinates. */
export function DebugOverlay() {
  const [picked, setPicked] = useState("Click the map to read coordinates");
  const pick = (e: MouseEvent<SVGSVGElement>): void => {
    const box = e.currentTarget.getBoundingClientRect();
    const x = Math.round(((e.clientX - box.left) / box.width) * REF.w);
    const y = Math.round(((e.clientY - box.top) / box.height) * REF.h);
    setPicked(`${x}, ${y}`);
    void navigator.clipboard?.writeText(`${x}, ${y}`).catch(() => undefined);
  };
  return (
    <svg viewBox="0 0 1280 720" className="absolute inset-0 z-20 size-full cursor-crosshair" onClick={pick}>
      {ROOMS.map((r) => (
        <polygon
          key={r.id}
          points={points(r.polygon)}
          fill={r.color}
          fillOpacity={0.15}
          stroke="#e11"
          strokeWidth={1.2}
        />
      ))}
      {HOTSPOTS.map(({ id, plate, feet, crates }) => (
        <g key={id} fontSize={7} fill="#c00">
          <rect x={plate.x} y={plate.y} width={plate.w} height={plate.h} fill="none" stroke="#e11" />
          <text x={plate.x} y={plate.y - 2}>
            {id}: {plate.x},{plate.y}
          </text>
          <ellipse cx={feet.x} cy={feet.y} rx={feet.r} ry={feet.r * 0.52} fill="none" stroke="#06c" />
          <circle cx={crates.x} cy={crates.y} r={3} fill="#a0a" />
        </g>
      ))}
      {GATES.map((g) => (
        <circle key={g.id} cx={g.x} cy={g.y} r={g.size / 2} fill="none" stroke="#0a0" strokeWidth={1.5} />
      ))}
      <rect x={560} y={60} width={230} height={22} rx={4} fill="#1f2f3f" />
      <text x={675} y={75} textAnchor="middle" fontSize={12} fill="#fff">
        {picked}
      </text>
    </svg>
  );
}
