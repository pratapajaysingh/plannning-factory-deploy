import { API, api } from "./api";
import type { RunEvent } from "./types";

export const EVENT_TYPES = [
  "station.started", "station.progress", "station.completed", "station.failed", "station.skipped",
  "crate.created", "crate.moved", "crate.status_changed", "gate.opened", "gate.resolved", "loop.retry",
  "quest.updated", "phase.updated", "score.updated", "run.completed", "run.paused",
] as const; // prettier-ignore

/** Live events after `after`. The browser reconnects by itself and sends Last-Event-ID. */
export function listen(
  runId: string,
  after: number,
  onEvents: (events: RunEvent[]) => void,
  onStatus: (connected: boolean) => void,
): () => void {
  if (process.env.NEXT_PUBLIC_LIVE === "poll") return poll(runId, after, onEvents, onStatus);
  const source = new EventSource(`${API}/api/runs/${runId}/events?after=${after}`, { withCredentials: true });
  let failures = 0;
  let cursor = after;
  let stopPolling: (() => void) | undefined;
  let queue: RunEvent[] = [];
  let timer: ReturnType<typeof setTimeout> | null = null;
  const flush = (): void => {
    timer = null;
    const batch = queue;
    queue = [];
    if (batch.length) {
      cursor = Math.max(cursor, batch.at(-1)!.id);
      onEvents(batch);
    }
  };
  const receive = (m: MessageEvent<string>): void => {
    queue.push(JSON.parse(m.data) as RunEvent);
    timer ??= setTimeout(flush, 30);
  };
  for (const type of EVENT_TYPES) source.addEventListener(type, receive);
  source.onopen = () => onStatus(true);
  source.onerror = () => {
    onStatus(false);
    if (++failures < 3 || stopPolling) return;
    source.close();
    if (timer) clearTimeout(timer);
    flush();
    stopPolling = poll(runId, cursor, onEvents, onStatus);
  };
  return () => {
    stopPolling?.();
    if (timer) clearTimeout(timer);
    source.close();
  };
}

/** Asks for new events every second, for tunnels that hold back a live stream. */
function poll(
  runId: string,
  after: number,
  onEvents: (events: RunEvent[]) => void,
  onStatus: (connected: boolean) => void,
): () => void {
  let last = after;
  let stopped = false;
  let timer: ReturnType<typeof setTimeout>;
  const ask = async (): Promise<void> => {
    try {
      const events = await api.log(runId, last);
      if (stopped) return;
      onStatus(true);
      last = events.at(-1)?.id ?? last;
      if (events.length) onEvents(events);
    } catch {
      if (stopped) return;
      onStatus(false);
    }
    timer = setTimeout(() => void ask(), 1000);
  };
  void ask();
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
