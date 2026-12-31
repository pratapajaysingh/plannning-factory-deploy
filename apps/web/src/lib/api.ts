import type { Brief, Competitor, FactoryState, Project, Question, Registry, Run, RunEvent } from "./types";

export const API = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API}/api${path}`, { ...init, credentials: "include" });
  } catch {
    throw new ApiError("The factory server is not answering. Check that it is running, then try again.", 0);
  }
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: unknown } | null;
    const detail = typeof body?.detail === "string" ? body.detail : "Something in the form is not valid.";
    throw new ApiError(res.status >= 500 ? "The server had a problem. Try again." : detail, res.status);
  }
  return (await res.json()) as T;
}

const post = <T>(path: string, body: unknown): Promise<T> =>
  request<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export interface RunOptions {
  research: "auto" | "on" | "off";
  innovation: boolean;
  tech_review: boolean;
  inject: string[];
}

export interface GrillAnswer {
  qid: string;
  action: "answer" | "dont_know" | "ask_client" | "skip" | "stop";
  answer?: string;
  has_authority?: boolean;
}

export interface Packet {
  title: string;
  open: boolean;
  answered: boolean;
  round: number;
  summary: string;
  confirmed: string[];
  questions: Question[];
  ideas: { id: string; title: string; description: string }[];
}

export interface PacketAnswers {
  round: number;
  respondent: string;
  answers: { question_id: string; answer: string }[];
  idea_decisions: { idea_id: string; decision: "accept" | "defer" | "reject" }[];
  scope_changed: boolean;
}

export const api = {
  health: () => request<{ llm_mode: string }>("/health"),
  agents: () => request<Registry>("/agents"),
  prompt: (station: number) => request<{ prompt: string }>(`/agents/${station}/prompt`),
  projects: () => request<Project[]>("/projects"),
  project: (id: string) => request<Project>(`/projects/${id}`),
  createProject: (body: {
    title: string;
    client_name: string;
    raw_text: string;
    files: { name: string; content_base64: string }[];
  }) => post<Project>("/projects", body),
  startRun: (project: string, options: Partial<RunOptions>) => post<Run>(`/projects/${project}/runs`, options),
  run: (id: string) => request<Run>(`/runs/${id}`),
  retry: (id: string) => post(`/runs/${id}/retry`, {}),
  state: (id: string) => request<FactoryState>(`/runs/${id}/state`),
  log: (id: string, after = 0) => request<RunEvent[]>(`/runs/${id}/log?after=${after}`),
  grill: (id: string, body: GrillAnswer) => post(`/runs/${id}/grill/answer`, body),
  gate: (id: string, gate: string, body: { action: string; competitors?: Competitor[] } & Record<string, unknown>) =>
    post(`/runs/${id}/gates/${gate}`, body),
  briefs: (project: string) => request<Brief[]>(`/projects/${project}/briefs`),
  packetMarkdown: (project: string) => request<{ markdown: string }>(`/projects/${project}/packet`),
  packet: (token: string) => request<Packet>(`/client/${token}`),
  sendAnswers: (token: string, body: PacketAnswers) => post(`/client/${token}/answers`, body),
};

/** Downloads an export under the file name the server chose. */
export async function download(
  project: string,
  body: { format: "md" | "json" | "csv"; what?: string },
  runId?: string | null,
): Promise<void> {
  const query = runId ? `?run_id=${encodeURIComponent(runId)}` : "";
  const res = await fetch(`${API}/api/projects/${project}/export${query}`, {
    credentials: "include",
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new ApiError("This file is not ready yet.", res.status);
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") ?? "")?.[1] ?? "export.txt";
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement("a"), { href: url, download: name });
  a.click();
  URL.revokeObjectURL(url);
}
