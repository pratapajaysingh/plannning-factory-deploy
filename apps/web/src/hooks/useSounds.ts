"use client";

import { useEffect } from "react";
import { play } from "@/lib/sound";
import { usePrefs } from "@/store/usePrefs";
import { useRunStore } from "@/store/useRunStore";

/** Short tones for new events. Stored history stays silent. */
export function useSounds(): void {
  useEffect(
    () =>
      useRunStore.subscribe((now, before) => {
        if (!usePrefs.getState().sound || !now.live || !before.live || now.events === before.events) return;
        const fresh = now.events.slice(before.events.length);
        if (now.view.stars > before.view.stars) play("star");
        else if (fresh.some((e) => e.type === "gate.resolved" && e.gate !== "grill")) play("stamp");
        else if (fresh.some((e) => e.type === "station.completed")) play("ding");
      }),
    [],
  );
}
