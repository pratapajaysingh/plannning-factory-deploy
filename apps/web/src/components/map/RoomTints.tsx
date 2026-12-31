"use client";

import { HOTSPOTS, hotspot } from "@/lib/hotspots";
import { points, ROOMS } from "@/lib/rooms";
import type { Registry } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";

/** Floor ring with a gap at the back, so it reads as lying behind the robot's legs. */
function ringPath(x: number, y: number, r: number): string {
  const ry = r * 0.52;
  const at = (deg: number): string => {
    const a = (deg * Math.PI) / 180;
    return `${(x + r * Math.cos(a)).toFixed(1)} ${(y + ry * Math.sin(a)).toFixed(1)}`;
  };
  return `M ${at(-48)} A ${r} ${ry} 0 1 1 ${at(228)}`;
}

/** Free wall space, so the ribbon covers no name plate. */
const RIBBON: Record<string, string> = { research: "912 203", ideas: "1100 284" };

/** Everything that lights up under the name plates: rooms, ribbons and floor rings. */
export function RoomTints({ registry }: { registry: Registry }) {
  const view = useRunStore((s) => s.view);
  const roomOf = (id: number | null) => registry.stations.find((s) => s.id === id)?.room;
  const activeRoom = roomOf(view.active);
  const waiting = view.status === "waiting";
  const skippedRooms = ROOMS.filter(
    (room) =>
      room.optional &&
      registry.stations.filter((s) => s.room === room.id).every((s) => view.stations[s.id]?.state === "skipped"),
  );

  return (
    <svg aria-hidden viewBox="0 0 1280 720" className="pointer-events-none absolute inset-0 size-full">
      {ROOMS.map((room) => {
        const active = room.id === activeRoom;
        const dim = waiting && !active;
        return (
          <polygon
            key={room.id}
            data-room={room.id}
            points={points(room.polygon)}
            fill={active ? room.color : "#0e161e"}
            fillOpacity={active ? 0.16 : dim ? 0.3 : 0}
            stroke={waiting ? "#F3C64B" : "#ffffff"}
            strokeWidth={3}
            strokeLinejoin="round"
            strokeOpacity={active ? 0.95 : 0}
            className="transition-[fill,fill-opacity,stroke-opacity] duration-500"
          />
        );
      })}
      {skippedRooms.map((room) => (
        <g key={room.id} data-skipped={room.id}>
          <polygon points={points(room.polygon)} fill="#0E161E" fillOpacity={0.62} />
          <g transform={`translate(${RIBBON[room.id]})`}>
            <rect x={-52} y={-14} width={104} height={28} rx={6} fill="#2B455E" />
            <text y={5} textAnchor="middle" fill="#fff" fontSize={14} fontWeight={600}>
              Skipped
            </text>
          </g>
        </g>
      ))}
      {HOTSPOTS.map(({ id }) => {
        const state = view.stations[id]?.state;
        const color =
          state === "working"
            ? "#7DF58A"
            : state === "waiting_human"
              ? "#FFCF3F"
              : state === "retrying"
                ? "#FF9A3D"
                : null;
        if (!color) return null;
        const { x, y, r } = hotspot(id).feet;
        return (
          <g key={id} className="ring-pulse" data-ring={id} fill="none" strokeLinecap="round">
            <path d={ringPath(x, y, r)} stroke={color} strokeWidth={8} opacity={0.35} />
            <path d={ringPath(x, y, r)} stroke={color} strokeWidth={3.2} />
          </g>
        );
      })}
    </svg>
  );
}
