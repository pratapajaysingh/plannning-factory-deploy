"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api } from "@/lib/api";
import type { Run } from "@/lib/types";
import { cn, dateTime } from "@/lib/utils";

const STATUS: Record<Run["status"], { label: string; dot: string }> = {
  queued: { label: "Starting", dot: "bg-focus" },
  running: { label: "Working", dot: "bg-focus" },
  waiting: { label: "Waiting for an answer", dot: "bg-gate" },
  failed: { label: "Stopped by an error", dot: "bg-danger" },
  completed: { label: "Ready for developers", dot: "bg-ok" },
};

/** Only offered when there is something to go to. */
export function ProjectsLink() {
  const { data = [] } = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  if (!data.length) return null;
  return (
    <a href="#projects" className="hover:bg-soft -mr-3 inline-flex min-h-11 items-center rounded-lg px-3 font-medium">
      Your projects
    </a>
  );
}

export function ProjectList() {
  const { data = [], error } = useQuery({ queryKey: ["projects"], queryFn: api.projects });
  if (!data.length && !error) return null;
  return (
    <section id="projects" className="mx-auto max-w-[120rem] px-5 py-12 sm:px-8 min-[1200px]:px-14">
      <h2 className="mb-4 text-[2rem] font-medium tracking-[-0.03em]">Your projects</h2>
      {error && (
        <p role="alert" className="text-danger font-medium">
          {error.message}
        </p>
      )}
      <ul className="divide-line border-line divide-y border-y">
        {data.map((p) => {
          const status = p.latest_run ? STATUS[p.latest_run.status] : { label: "Not started", dot: "bg-control" };
          return (
            <li key={p.id}>
              <Link
                href={`/projects/${p.id}`}
                className="hover:bg-soft grid gap-x-8 px-1 py-3.5 transition-colors sm:grid-cols-[minmax(0,1fr)_13rem_11rem] sm:items-center"
              >
                <span className="min-w-0 truncate font-medium">{p.title}</span>
                <span className="flex items-center gap-2.5">
                  <span aria-hidden className={cn("size-2 rounded-full", status.dot)} />
                  {status.label}
                </span>
                <span className="text-muted text-sm tabular-nums sm:text-right">{dateTime(p.created_at)}</span>
              </Link>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
