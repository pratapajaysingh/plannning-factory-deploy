"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { RunEvent } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";

export interface Replay {
  playing: boolean;
  speed: number;
  done: number;
  total: number;
  error: string;
  toggle: () => void;
  setSpeed: (speed: number) => void;
  restart: () => void;
}

const MAX_GAP_MS = 2500; // long waits for a person are shortened

/** Plays a stored run through the same store the live stream uses. */
export function useReplay(runId: string | null): Replay {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [done, setDone] = useState(0);
  const [playing, setPlaying] = useState(true);
  const [speed, setSpeed] = useState(4);
  const [error, setError] = useState("");
  const [shown, setShown] = useState(runId);
  if (runId !== shown) {
    setShown(runId);
    setEvents([]);
    setDone(0);
    setPlaying(true);
    setError("");
  }
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    if (!runId) return;
    let cancelled = false;
    useRunStore.getState().open(runId);
    api.log(runId).then(
      (log) => !cancelled && setEvents(log),
      (e: Error) => !cancelled && setError(e.message),
    );
    return () => {
      cancelled = true;
    };
  }, [runId]);

  useEffect(() => {
    if (!playing || done >= events.length) return;
    // Events written within 40 ms of each other belong to one visual step.
    const at = Date.parse(events[done]!.ts);
    let end = done + 1;
    while (end < events.length && Date.parse(events[end]!.ts) - at < 40) end++;
    const gap = done === 0 ? 0 : Math.min(at - Date.parse(events[done - 1]!.ts), MAX_GAP_MS);
    timer.current = setTimeout(() => {
      useRunStore.getState().push(events.slice(done, end), true);
      setDone(end);
    }, gap / speed);
    return () => clearTimeout(timer.current);
  }, [events, done, playing, speed]);

  const restart = useCallback(() => {
    if (runId) useRunStore.getState().open(runId);
    setDone(0);
    setPlaying(true);
  }, [runId]);

  return { playing, speed, done, total: events.length, error, toggle: () => setPlaying((p) => !p), setSpeed, restart };
}
