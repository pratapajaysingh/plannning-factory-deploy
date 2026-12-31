"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { listen } from "@/lib/sse";
import { useRunStore } from "@/store/useRunStore";

/** Loads the stored log in one go, then follows the live stream. */
export function useRunEvents(runId: string | null): { connected: boolean; error: string } {
  const [connected, setConnected] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!runId) return;
    let stop = (): void => {};
    let cancelled = false;
    let retry: ReturnType<typeof setTimeout>;
    const { open, push } = useRunStore.getState();
    open(runId);
    const load = async (): Promise<void> => {
      try {
        const log = await api.log(runId);
        if (cancelled) return;
        setError("");
        push(log, false);
        stop = listen(
          runId,
          log.at(-1)?.id ?? 0,
          (events) => {
            if (!cancelled) push(events, true);
          },
          (ok) => {
            if (!cancelled) setConnected(ok);
          },
        );
      } catch (e) {
        if (cancelled) return;
        setConnected(false);
        setError((e as Error).message);
        retry = setTimeout(() => void load(), 2000);
      }
    };
    void load();
    return () => {
      cancelled = true;
      clearTimeout(retry);
      stop();
    };
  }, [runId]);

  return { connected, error };
}
