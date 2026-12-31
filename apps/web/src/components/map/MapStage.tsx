"use client";

import { Minus, Plus } from "lucide-react";
import { useState } from "react";
import { QuestCard } from "@/components/hud/QuestCard";
import { TopPlate } from "@/components/hud/TopPlate";
import { type GateId, REF } from "@/lib/hotspots";
import { roomById } from "@/lib/rooms";
import type { Status } from "@/lib/status";
import type { Registry } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";
import { CrateLegend } from "./CrateLegend";
import { CratesLayer } from "./CratesLayer";
import { DebugOverlay } from "./DebugOverlay";
import { GateSeals } from "./GateSeals";
import { HotspotsLayer } from "./HotspotsLayer";
import { RoomTints } from "./RoomTints";

const ZOOM = 1.6;

/** The factory. The image is the world; every layer above it uses the same coordinates. */
export function MapStage({
  registry,
  debug,
  onStation,
  onGate,
  onStatus,
  station,
  dock,
}: {
  registry: Registry;
  debug: boolean;
  onStation: (id: number) => void;
  onGate: (gate: GateId) => void;
  onStatus: (status: Status) => void;
  /** The open station, if any. */
  station: number | null;
  /** Width in pixels that a panel covers on the right, or 0. */
  dock: number;
}) {
  const running = useRunStore((s) => s.view.active);
  const [reached, setReached] = useState<number | null>(null); // the station the keyboard is on
  const active = station ?? reached ?? running;
  const [focused, setFocused] = useState(false);
  const [width, setWidth] = useState(1000);
  const room = roomById(registry.stations.find((s) => s.id === active)?.room ?? "lobby");
  // The camera puts the active room in the middle of the space the panel leaves free.
  const zoom = focused || dock ? ZOOM : 1;
  const edge = (1 - zoom) * 100;
  const pan = (at: number, covered: number): string =>
    `clamp(${edge}% - ${covered}px, ${50 - at * zoom * 100}% - ${covered / 2}px, 0px)`;
  const camera =
    zoom === 1
      ? "translate(0px, 0px) scale(1)"
      : `translate(${pan(room.center.x / REF.w, dock)}, ${pan(room.center.y / REF.h, 0)}) scale(${zoom})`;
  const aside = { transform: `translateX(${-dock / 2}px)` };

  return (
    <div className="relative">
      <div
        className="overflow-auto overscroll-contain min-[900px]:grid min-[900px]:h-[calc(100dvh-3.75rem)] min-[900px]:content-center min-[900px]:overflow-hidden"
        data-testid="map-scroll"
        // Focus can scroll a clipped area. The camera moves instead, so the page stays in place.
        onScroll={(e) => window.innerWidth >= 900 && e.currentTarget.scrollTo(0, 0)}
        onFocus={(e) => setReached(Number(e.target.closest<HTMLElement>("[data-station]")?.dataset.station) || null)}
        onBlur={() => setReached(null)}
      >
        <div
          className="stage relative mx-auto max-[899px]:overflow-hidden"
          style={{ ["--map-width" as string]: `${width}px` }}
          data-testid="stage"
        >
          <div
            className="absolute inset-0 ease-soft origin-top-left transition-transform duration-[1100ms]"
            style={{ transform: camera }}
          >
            {/* eslint-disable-next-line @next/next/no-img-element -- the map is served at its exact size */}
            <img
              src="/planning-factory.png"
              width={REF.w}
              height={REF.h}
              alt="The planning factory: seven rooms around a lobby, with a robot at each station."
              draggable={false}
              className="block size-full select-none"
            />
            <RoomTints registry={registry} />
            <CratesLayer />
            <GateSeals onOpen={onGate} />
            <HotspotsLayer registry={registry} onOpen={onStation} />
            {debug && <DebugOverlay />}
          </div>
        </div>
      </div>
      <div className="max-[899px]:hidden">
        <div
          className="ease-soft pointer-events-none absolute inset-x-0 top-0 z-10 flex justify-center transition-transform duration-[1100ms]"
          style={aside}
        >
          <TopPlate />
        </div>
        <QuestCard onClick={() => setFocused(!focused)} />
      </div>
      <div className="absolute right-5 bottom-5 z-10 max-[899px]:hidden" style={{ marginRight: dock }}>
        <CrateLegend onPick={onStatus} />
      </div>
      <div className="absolute right-3 bottom-3 z-10 flex gap-2 min-[900px]:hidden">
        <ZoomButton label="Zoom out" onClick={() => setWidth(Math.max(700, width - 250))} Icon={Minus} />
        <ZoomButton label="Zoom in" onClick={() => setWidth(Math.min(2000, width + 250))} Icon={Plus} />
      </div>
    </div>
  );
}

function ZoomButton({ label, onClick, Icon }: { label: string; onClick: () => void; Icon: typeof Plus }) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      className="border-line bg-card shadow-soft grid size-11 place-items-center rounded-full border"
    >
      <Icon aria-hidden className="size-5" />
    </button>
  );
}
