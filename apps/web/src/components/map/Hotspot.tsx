"use client";

import { Check, Hand, RotateCw, X } from "lucide-react";
import { cq, type Hotspot as Spot, left, top } from "@/lib/hotspots";
import type { Station } from "@/lib/types";
import { cn } from "@/lib/utils";
import type { StationView } from "@/store/reducer";

export const STATE_LABEL: Record<StationView["state"], string> = {
  idle: "not started",
  working: "working",
  waiting_human: "waiting for you",
  done: "done",
  retrying: "trying again",
  failed: "failed",
  skipped: "skipped",
};

/** The name plate from the image, redrawn on top of itself so it can change with the station. */
export function Hotspot({
  spot,
  station,
  view,
  onOpen,
}: {
  spot: Spot;
  station: Station;
  view: StationView;
  onOpen: (id: number) => void;
}) {
  const { plate, lines } = spot;
  const disc = 14;
  const skipped = view.state === "skipped";
  const busy = view.state === "working" || view.state === "retrying";
  return (
    <button
      type="button"
      data-station={spot.id}
      data-state={view.state}
      aria-label={`Station ${spot.id}, ${station.game_name}, ${STATE_LABEL[view.state]}`}
      onClick={() => onOpen(spot.id)}
      className={cn(
        "group absolute flex items-center border font-semibold transition-colors duration-200",
        "border-white bg-white text-[#1c2730] shadow-[0_0.08cqw_0.2cqw_rgb(20_30_40/0.35)] hover:bg-[#e6edf3]",
        skipped && "border-dashed border-[#8f979d] bg-[#dcdcd5] text-[#626b72] shadow-none",
        view.state === "waiting_human" && "border-gate bg-[#ffe9a6]",
        view.state === "failed" && "shake-once border-[#b3322d] bg-[#fbe3e1]",
      )}
      style={{
        left: left(plate.x),
        top: top(plate.y),
        minWidth: cq(plate.w),
        height: cq(plate.h + 1),
        borderRadius: cq(9),
        paddingLeft: cq(1),
        paddingRight: cq(5),
        gap: cq(3.5),
        fontSize: cq(lines ? 9.6 : 10.4),
        lineHeight: 1.08,
      }}
    >
      {/* Larger touch target than the printed plate */}
      <span aria-hidden className="absolute" style={{ inset: cq(-7) }} />
      <span
        aria-hidden
        className={cn(
          "relative grid shrink-0 place-items-center rounded-full text-white",
          skipped ? "bg-[#7d868c]" : "bg-[#23384b]",
        )}
        style={{
          width: cq(disc),
          height: cq(disc),
          fontSize: cq(8.4),
          letterSpacing: "-0.04em",
        }}
      >
        {spot.id}
      </span>
      <span aria-hidden className={cn("relative whitespace-nowrap", lines && "text-left")}>
        {lines ? (
          <>
            {lines[0]}
            <br />
            {lines[1]}
          </>
        ) : (
          station.game_name
        )}
      </span>
      {busy && <Typing />}
      <Badge view={view} />
    </button>
  );
}

function Typing() {
  return (
    <span
      aria-hidden
      className="absolute flex items-center rounded-full border border-[#b9bfc2] bg-white"
      style={{ bottom: `calc(100% + ${cq(2)})`, left: cq(4), padding: `${cq(3)} ${cq(5)}`, gap: cq(2.5) }}
    >
      {[0, 1, 2].map((i) => (
        <span
          key={i}
          className="typing-dot rounded-full bg-[#23384b]"
          style={{ width: cq(3), height: cq(3), animationDelay: `${i * 0.15}s` }}
        />
      ))}
    </span>
  );
}

function Badge({ view }: { view: StationView }) {
  const size = { width: cq(12), height: cq(12), top: cq(-6), right: cq(-5) };
  const base = "absolute grid place-items-center rounded-full border border-white text-white";
  const icon = { width: "72%", height: "72%", strokeWidth: 3.2 };
  if (view.state === "done")
    return (
      <span aria-hidden className={cn(base, "bg-[#27714a]")} style={size}>
        <Check style={icon} />
      </span>
    );
  if (view.state === "failed")
    return (
      <span aria-hidden className={cn(base, "bg-[#b3322d]")} style={size}>
        <X style={icon} />
      </span>
    );
  if (view.state === "waiting_human")
    return (
      <span
        aria-hidden
        className={cn(base, "bg-gate text-[#3d2c00]")}
        style={{ ...size, width: cq(16), height: cq(16), top: cq(-10) }}
      >
        <Hand style={icon} />
      </span>
    );
  if (view.state === "retrying")
    return (
      <span
        aria-hidden
        className="absolute flex items-center rounded-full border border-white bg-[#b4530d] text-white"
        style={{ top: cq(-9), right: cq(-9), padding: `${cq(1.5)} ${cq(4)}`, gap: cq(2), fontSize: cq(8) }}
      >
        <RotateCw style={{ width: cq(8), height: cq(8) }} strokeWidth={3} />
        {view.attempt}/{view.max}
      </span>
    );
  return null;
}
