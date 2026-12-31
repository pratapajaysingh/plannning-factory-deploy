"use client";

import { STATE_LABEL } from "@/components/map/Hotspot";
import { ROOMS } from "@/lib/rooms";
import type { Registry } from "@/lib/types";
import { cn } from "@/lib/utils";
import { useRunStore } from "@/store/useRunStore";

/** The factory as a plain list: for screen readers and small phones. */
export function ListMode({ registry, onOpen }: { registry: Registry; onOpen: (id: number) => void }) {
  const stations = useRunStore((s) => s.view.stations);
  const rooms = [...ROOMS].sort((a, b) => first(registry, a.id) - first(registry, b.id));
  return (
    <div className="grid gap-x-10 gap-y-8 px-4 py-6 md:grid-cols-2 lg:grid-cols-3">
      {rooms.map((room) => (
        <section key={room.id}>
          <h2 className="mb-2 flex items-center gap-2 text-lg font-medium">
            <span aria-hidden className="size-3.5 rounded-full" style={{ background: room.color }} />
            {room.name}
          </h2>
          <ul className="divide-line border-line divide-y border-y">
            {registry.stations
              .filter((s) => s.room === room.id)
              .map((s) => {
                const v = stations[s.id];
                if (!v) return null;
                const busy = ["working", "retrying"].includes(v.state);
                return (
                  <li key={s.id}>
                    <button
                      type="button"
                      onClick={() => onOpen(s.id)}
                      className="flex w-full items-start gap-3 py-3 text-left hover:bg-soft"
                    >
                      <span
                        className={cn(
                          "grid size-7 shrink-0 place-items-center rounded-full text-sm font-medium text-white",
                          v.state === "skipped" ? "bg-[#5a6771]" : "bg-hud",
                        )}
                      >
                        {s.id}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex justify-between gap-2">
                          <span className="font-medium">{s.game_name}</span>
                          <span
                            className={cn(
                              "text-sm",
                              v.state === "done" && "text-ok",
                              v.state === "failed" && "text-danger",
                              (busy || v.state === "waiting_human") && "font-medium",
                            )}
                          >
                            {STATE_LABEL[v.state]}
                          </span>
                        </span>
                        <span className="text-muted block text-sm">{v.error || v.message || v.summary}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
          </ul>
        </section>
      ))}
    </div>
  );
}

const first = (registry: Registry, room: string): number => registry.stations.find((s) => s.room === room)?.id ?? 99;
