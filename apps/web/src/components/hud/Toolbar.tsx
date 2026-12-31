"use client";

import { useQuery } from "@tanstack/react-query";
import { List, Map as MapIcon, Play, Volume2, VolumeX } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import { api } from "@/lib/api";
import type { Project } from "@/lib/types";
import { cn, dateTime } from "@/lib/utils";
import { usePrefs } from "@/store/usePrefs";
import { useRunStore } from "@/store/useRunStore";

export const VIEWS = ["factory", "brief", "research", "ideas", "questions", "backlog", "timeline"] as const;
export type View = (typeof VIEWS)[number];

export function Toolbar({
  project,
  view,
  list,
  mock,
  href,
  onRun,
}: {
  project: Project;
  view: View;
  list: boolean;
  mock: boolean;
  href: (change: Record<string, string | null>) => string;
  onRun: () => void;
}) {
  const router = useRouter();
  const { sound, toggleSound, setList } = usePrefs();
  const { data: projects = [project] } = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  const unavailable = useRunStore((s) => Object.values(s.view.stations).some((x) => x.unpriced));
  const cost = useRunStore((s) => Object.values(s.view.stations).reduce((n, x) => n + x.cost, 0));
  const tokens = useRunStore((s) => Object.values(s.view.stations).reduce((n, x) => n + x.tokens, 0));
  return (
    <header className="bg-scene sticky top-0 z-30 flex items-center gap-x-3 px-3 min-[900px]:h-15 min-[900px]:px-5 max-[899px]:flex-wrap max-[899px]:py-1">
      <Select
        quiet
        label="Project"
        className="w-52 text-[1.05rem] font-semibold tracking-[-0.01em] max-[1100px]:w-38"
        value={project.id}
        onChange={(id) => router.push(id === "new" ? "/" : `/projects/${id}`)}
        options={[
          ...(projects.some((p) => p.id === project.id) ? projects : [project, ...projects]).map((p) => ({
            value: p.id,
            label: p.title,
            hint: dateTime(p.created_at),
          })),
          { value: "new", label: "New project", apart: true },
        ]}
      />
      <nav aria-label="Views" className="flex min-w-0 overflow-x-auto max-[899px]:order-last max-[899px]:w-full">
        {VIEWS.map((v) => (
          <Link
            key={v}
            href={href({ view: v === "factory" ? null : v })}
            aria-current={v === view ? "page" : undefined}
            className={cn(
              "flex h-10 items-center rounded-lg px-3 capitalize -outline-offset-3 transition-colors hover:bg-white/10 max-[1100px]:px-2.5",
              v === view ? "bg-white/12 font-medium" : "text-muted hover:text-ink",
            )}
          >
            {v}
          </Link>
        ))}
      </nav>
      <div className="ml-auto flex items-center">
        <span className="mr-2 text-sm whitespace-nowrap text-muted max-[1279px]:hidden">
          {mock
            ? "Sample data"
            : `${tokens.toLocaleString()} tokens, ${unavailable || !tokens ? "cost unavailable" : `$${cost.toFixed(2)}`}`}
        </span>
        <Icon
          label={list ? "Show the map" : "Show as a list"}
          onClick={() => setList(!list)}
          Icon={list ? MapIcon : List}
        />
        <Icon
          label={sound ? "Turn sound off" : "Turn sound on"}
          onClick={toggleSound}
          Icon={sound ? Volume2 : VolumeX}
        />
        <Button size="sm" variant="outline" className="ml-2" onClick={onRun}>
          <Play aria-hidden className="size-4" /> New run
        </Button>
      </div>
    </header>
  );
}

function Icon({ label, onClick, Icon: Glyph }: { label: string; onClick: () => void; Icon: typeof List }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      onClick={onClick}
      className="grid size-11 place-items-center rounded-lg transition-colors hover:bg-white/10"
    >
      <Glyph aria-hidden className="size-5" strokeWidth={1.75} />
    </button>
  );
}
