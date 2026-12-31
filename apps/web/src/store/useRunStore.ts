import { create } from "zustand";
import type { RunEvent } from "@/lib/types";
import { emptyView, reduceAll, type RunView } from "./reducer";

interface RunStore {
  runId: string | null;
  events: RunEvent[];
  view: RunView;
  /** False while stored events are being replayed, so old moves and sounds are not played again. */
  live: boolean;
  open: (runId: string) => void;
  push: (events: RunEvent[], live: boolean) => void;
}

export const useRunStore = create<RunStore>((set) => ({
  runId: null,
  events: [],
  view: emptyView(),
  live: false,
  open: (runId) => set({ runId, events: [], view: emptyView(), live: false }),
  push: (incoming, live) =>
    set((s) => {
      const fresh = Array.from(
        new Map(incoming.filter((e) => e.run_id === s.runId && e.id > s.view.lastId).map((e) => [e.id, e])).values(),
      ).sort((a, b) => a.id - b.id);
      if (!fresh.length) return s.live === live ? s : { live };
      return { events: [...s.events, ...fresh], view: reduceAll(fresh, s.view), live };
    }),
}));
