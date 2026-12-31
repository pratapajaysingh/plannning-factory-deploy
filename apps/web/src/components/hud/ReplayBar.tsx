"use client";

import { Pause, Play, RotateCcw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Choice } from "@/components/ui/form";
import type { Replay } from "@/hooks/useReplay";

export function ReplayBar({ replay, onClose }: { replay: Replay; onClose: () => void }) {
  const ended = replay.total > 0 && replay.done >= replay.total;
  return (
    <div className="border-line flex flex-wrap items-center gap-3 border-b bg-soft px-4 py-2">
      <strong className="font-medium">Replay</strong>
      {ended ? (
        <Button size="sm" onClick={replay.restart}>
          <RotateCcw aria-hidden className="size-4" /> Play again
        </Button>
      ) : (
        <Button size="sm" onClick={replay.toggle}>
          {replay.playing ? <Pause aria-hidden className="size-4" /> : <Play aria-hidden className="size-4" />}
          {replay.playing ? "Pause" : "Play"}
        </Button>
      )}
      <Choice
        hideLegend
        legend="Speed"
        value={String(replay.speed)}
        onChange={(v) => replay.setSpeed(Number(v))}
        options={["1", "4", "16"].map((v) => ({ value: v, label: `${v}×` }))}
      />
      <progress
        aria-label="Replay position"
        className="accent-gate h-2 min-w-24 flex-1"
        value={replay.done}
        max={replay.total || 1}
      />
      <Button size="sm" variant="outline" onClick={onClose}>
        Leave replay
      </Button>
    </div>
  );
}
