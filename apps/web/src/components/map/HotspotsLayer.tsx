"use client";

import { HOTSPOTS } from "@/lib/hotspots";
import type { Registry } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";
import { Hotspot } from "./Hotspot";

export function HotspotsLayer({ registry, onOpen }: { registry: Registry; onOpen: (id: number) => void }) {
  const stations = useRunStore((s) => s.view.stations);
  return HOTSPOTS.map((spot) => {
    const station = registry.stations.find((s) => s.id === spot.id);
    const view = stations[spot.id];
    return station && view ? <Hotspot key={spot.id} spot={spot} station={station} view={view} onOpen={onOpen} /> : null;
  });
}
