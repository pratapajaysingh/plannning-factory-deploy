"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { StationDrawer } from "@/components/drawer/StationDrawer";
import { Celebration } from "@/components/gates/Celebration";
import { GateDialogs } from "@/components/gates/GateDialogs";
import { CompactHud } from "@/components/hud/CompactHud";
import { Notice } from "@/components/hud/Notice";
import { ReplayBar } from "@/components/hud/ReplayBar";
import { DEFAULT_OPTIONS, RunOptions } from "@/components/hud/RunOptions";
import { StressStrip } from "@/components/hud/StressStrip";
import { Toolbar, type View, VIEWS } from "@/components/hud/Toolbar";
import { MapStage } from "@/components/map/MapStage";
import { Empty } from "@/components/ui/bits";
import { Button } from "@/components/ui/button";
import { Dialog, DOCK } from "@/components/ui/dialog";
import { ErrorNote } from "@/components/ui/form";
import { BacklogView } from "@/components/views/BacklogView";
import { BriefView } from "@/components/views/BriefView";
import { IdeasView } from "@/components/views/IdeasView";
import { ListMode } from "@/components/views/ListMode";
import { QuestionsView } from "@/components/views/QuestionsView";
import { ResearchView } from "@/components/views/ResearchView";
import { TimelineView } from "@/components/views/TimelineView";
import { useAutopilot } from "@/hooks/useAutopilot";
import { useReplay } from "@/hooks/useReplay";
import { useRunEvents } from "@/hooks/useRunEvents";
import { useSounds } from "@/hooks/useSounds";
import { useWide } from "@/hooks/useWide";
import { api } from "@/lib/api";
import { GATE_STATION, type GateId } from "@/lib/hotspots";
import type { Status } from "@/lib/status";
import type { Project, Registry } from "@/lib/types";
import { usePrefs } from "@/store/usePrefs";
import { useRunStore } from "@/store/useRunStore";

export function ProjectScreen({ projectId }: { projectId: string }) {
  const project = useQuery({ queryKey: ["project", projectId], queryFn: () => api.project(projectId) });
  const registry = useQuery({ queryKey: ["agents"], queryFn: api.agents, staleTime: Infinity });
  const error = project.error ?? registry.error;
  if (error)
    return (
      <main>
        <Empty title="This project could not be opened">
          {error.message}{" "}
          <Link href="/" className="font-medium underline underline-offset-4">
            See all projects
          </Link>
        </Empty>
      </main>
    );
  if (!project.data || !registry.data)
    return (
      <main className="text-muted p-10 text-center" aria-busy>
        Opening the factory…
      </main>
    );
  return <Screen project={project.data} registry={registry.data} />;
}

function Screen({ project, registry }: { project: Project; registry: Registry }) {
  const params = useSearchParams();
  const router = useRouter();
  const client = useQueryClient();
  const replayId = params.get("replay");
  const view = (VIEWS as readonly string[]).includes(params.get("view") ?? "")
    ? (params.get("view") as View)
    : "factory";
  const debug = params.get("debug") === "hotspots";
  const href = (change: Record<string, string | null>): string => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(change)) {
      if (v === null) next.delete(k);
      else next.set(k, v);
    }
    return `/projects/${project.id}${next.size ? `?${next}` : ""}`;
  };

  const run = project.latest_run;
  const { connected, error } = useRunEvents(replayId ? null : (run?.id ?? null));
  const replay = useReplay(replayId);
  useSounds();

  const runId = replayId ?? run?.id ?? null;
  const changes = useRunStore((s) =>
    s.events.reduce((n, e) => (/^(station\.(completed|skipped)|gate\.)/.test(e.type) ? n + 1 : n), 0),
  );
  const state = useQuery({
    queryKey: ["state", runId],
    queryFn: () => api.state(runId!),
    enabled: runId !== null && changes > 0,
  });
  useEffect(() => {
    if (!changes) return;
    void client.invalidateQueries({ queryKey: ["state", runId] });
    void client.invalidateQueries({ queryKey: ["project", project.id] });
    void client.invalidateQueries({ queryKey: ["briefs", project.id] });
  }, [changes, client, project.id, runId]);

  const [station, setStation] = useState<number | null>(null);
  const [filter, setFilter] = useState<Status | "all">("all");
  const [starting, setStarting] = useState(false);
  const [gateOpen, setGateOpen] = useState(false);
  const [seen, setSeen] = useState(0);
  const gate = useRunStore((s) => s.view.gate);
  const live = useRunStore((s) => s.live);
  const beside = useWide(900);
  const mock = process.env.NEXT_PUBLIC_JUDGE_MODE !== "true" && (run?.options.llm_mode ?? "mock") === "mock";
  const demo = params.get("demo") === "1" && mock && !replayId;
  if (gate && gate.eventId !== seen) {
    setSeen(gate.eventId);
    // On a small screen the panel would hide the demo, so there the demo plays without it.
    if (live && !replayId && (beside || !demo)) {
      setGateOpen(true); // a new decision opens by itself; after a refresh the map shows first
      setStation(null);
    }
  }

  const wide = useWide(600);
  const list = usePrefs((s) => s.list) ?? !wide;
  const [quick, setQuick] = useState<string | null>(null); // the run whose interview uses the suggestions
  const autopilotError = useAutopilot(
    demo ? "all" : quick !== null && quick === runId ? "questions" : "off",
    replayId ? null : runId,
    project,
  );
  const thinking = useRunStore((s) => s.view.stations[4]?.state === "working" && s.view.stations[4].runs > 0);
  const deciding = gateOpen && !replayId && (gate !== null || thinking);
  const dock = beside && (deciding || station !== null) ? DOCK : 0;
  const openStation = (id: number): void => {
    setGateOpen(false);
    setStation(id);
  };
  const openGate = (): void => {
    setStation(null);
    setGateOpen(true);
  };
  const pickGate = (id: GateId): void => {
    if (gate?.name === id && !replayId) openGate();
    else openStation(GATE_STATION[id]);
  };

  const inject = (run?.options.inject as string[] | undefined) ?? [];
  const notice = (
    <Notice
      floating={view === "factory" && !list}
      dock={dock}
      error={error || replay.error || autopilotError}
      connected={connected}
      replaying={replayId !== null}
      demo={demo}
      gateOpen={deciding}
      runId={runId}
      registry={registry}
      onGate={openGate}
      onTakeOver={() => router.replace(href({ demo: null }))}
      briefHref={href({ view: "brief" })}
      backlogHref={href({ view: "backlog" })}
      onDocument={view !== "factory"}
    />
  );

  return (
    <div className="flex min-h-dvh flex-col">
      <a
        href="#content"
        className="bg-hud sr-only z-50 rounded-lg px-4 py-3 font-medium text-white focus:not-sr-only focus:absolute focus:top-2 focus:left-2"
      >
        Skip to the content
      </a>
      <Toolbar project={project} view={view} list={list} mock={mock} href={href} onRun={() => setStarting(true)} />
      <main
        id="content"
        tabIndex={-1}
        className={`flex-1 outline-none ${view === "factory" && !list ? "bg-scene" : ""}`}
        style={view === "factory" && !list ? undefined : { paddingRight: dock }}
      >
        <h1 className="sr-only">{project.title}</h1>
        {replayId && <ReplayBar replay={replay} onClose={() => router.push(href({ replay: null }))} />}
        {(view !== "factory" || list) && notice}
        {view === "factory" && (
          <>
            {list ? (
              <>
                <CompactHud />
                <ListMode registry={registry} onOpen={openStation} />
              </>
            ) : (
              <div className="relative">
                <div className="min-[900px]:hidden">
                  <CompactHud />
                </div>
                {notice}
                <MapStage
                  registry={registry}
                  debug={debug}
                  station={station}
                  dock={dock}
                  onStation={openStation}
                  onGate={pickGate}
                  onStatus={(status) => {
                    setFilter(status);
                    router.push(href({ view: "brief" }));
                  }}
                />
                <StressStrip floating inject={inject} />
              </div>
            )}
            {list && <StressStrip floating={false} inject={inject} />}
            {!runId && (
              <Empty title="This project has not started">
                <Button onClick={() => setStarting(true)}>Start the factory</Button>
              </Empty>
            )}
          </>
        )}
        {view !== "factory" && (
          <div className="mx-auto max-w-[84rem] px-5 py-8 sm:px-8">
            {view === "brief" && (
              <BriefView projectId={project.id} state={state.data} filter={filter} onFilter={setFilter} />
            )}
            {view === "research" && <ResearchView projectId={project.id} state={state.data} />}
            {view === "ideas" && <IdeasView state={state.data} />}
            {view === "questions" && <QuestionsView state={state.data} project={project} />}
            {view === "backlog" && <BacklogView projectId={project.id} runId={runId} state={state.data} />}
            {view === "timeline" && <TimelineView registry={registry} runId={runId} projectId={project.id} />}
          </div>
        )}
      </main>
      <StationDrawer
        station={registry.stations.find((s) => s.id === station) ?? null}
        registry={registry}
        state={state.data}
        runId={replayId ? null : runId}
        onClose={() => setStation(null)}
        onGate={openGate}
      />
      {runId && !replayId && (
        <GateDialogs
          key={runId}
          runId={runId}
          project={project}
          state={state.data}
          open={gateOpen}
          onOpenChange={setGateOpen}
          auto={demo || quick === runId}
          onAuto={() => setQuick(runId)}
        />
      )}
      <NewRun
        project={project}
        mock={mock}
        open={starting}
        onOpenChange={setStarting}
        onStarted={() => router.push(`/projects/${project.id}`)}
      />
      <Celebration />
    </div>
  );
}

function NewRun({
  project,
  mock,
  open,
  onOpenChange,
  onStarted,
}: {
  project: Project;
  mock: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onStarted: () => void;
}) {
  const client = useQueryClient();
  const [options, setOptions] = useState(DEFAULT_OPTIONS);
  const start = useMutation({
    mutationFn: () => api.startRun(project.id, options),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ["project", project.id] });
      onOpenChange(false);
      onStarted();
    },
  });
  return (
    <Dialog
      open={open}
      onOpenChange={onOpenChange}
      title="Start a new run"
      description="The factory reads the same request again from the start."
      footer={
        <Button disabled={start.isPending} onClick={() => start.mutate()}>
          {start.isPending ? "Starting…" : "Start the factory"}
        </Button>
      }
    >
      <RunOptions value={options} onChange={setOptions} mock={mock} />
      <ErrorNote error={start.error} />
    </Dialog>
  );
}
