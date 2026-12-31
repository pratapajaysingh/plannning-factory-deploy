import type { GateId } from "./hotspots";
import type { Status } from "./status";

export interface RunEvent {
  id: number;
  run_id: string;
  ts: string;
  type: string;
  [key: string]: unknown;
}

export interface Station {
  id: number;
  name: string;
  game_name: string;
  room: string;
  kind: string;
  tier: string;
  description: string;
  inputs: string[];
  outputs: string[];
  prompt: string | null;
  substeps: { id: string; name: string }[];
}

export interface Registry {
  rooms: Record<string, { name: string; color: string; phase: number }>;
  stations: Station[];
}

export interface Run {
  id: string;
  project_id: string;
  status: "queued" | "running" | "waiting" | "failed" | "completed";
  options: Record<string, unknown> & { llm_mode?: string; research?: string };
  station: number | null;
  error: string | null;
  created_at: string;
}

export interface Project {
  id: string;
  title: string;
  client_name: string;
  created_at: string;
  client_token: string;
  latest_run: Run | null;
  source?: { documents: { id: string; name: string; text: string }[] };
}

export interface Requirement {
  id: string;
  text: string;
  status: Status;
  category: string;
  release: string;
  evidence: { quote: string; source_id: string }[];
  grill_ref: string | null;
  has_authority: boolean;
  origin: Status | null;
  from_gap: string | null;
  from_idea: string | null;
  approval: { by: string; at: string; response: string } | null;
  note: string | null;
}

export interface Gap {
  id: string;
  title: string;
  kind: "missing" | "ambiguous" | "conflicting";
  why: string;
  blocking: boolean;
  resolved_by: string | null;
}

export interface Idea {
  id: string;
  title: string;
  description: string;
  bucket: "adopt" | "improve" | "differentiate" | "avoid";
  basis: string;
  link: string;
  value: number;
  effort: number;
  fit: number;
  release: string;
  reason: string;
  hero: boolean;
  status: string;
}

export interface Question {
  id: string;
  text: string;
  why: string;
  options: string[];
}

export interface Check {
  id: string;
  label: string;
  passed: boolean;
  detail: string;
}

export interface Competitor {
  name: string;
  url: string;
  category: string;
  one_liner: string;
  access?: string;
  error?: string;
  fit_reason?: string;
  job_fit_score?: number;
  features?: string[];
  flow?: string[];
  flow_basis?: string;
  complaints?: string[];
  palette?: string[];
  screenshot?: string | null;
}

export interface Slice {
  id: string;
  title: string;
  goal: string;
  layers: string[];
  traces: string[];
  depends_on: string[];
  acceptance: string[];
  excludes: string[];
  mode: "afk" | "needs_human";
  tracer: boolean;
}

export interface GrillEntry {
  qid: string;
  question: string;
  title: string;
  action: string;
  answer: string | null;
  recommended: string;
}

export interface FactoryState {
  meta: { title: string; llm_mode: string; sample: boolean; usage: { tokens: number; cost_usd: number } };
  requirements: Requirement[];
  glossary: { term: string; definition: string; avoid: string[] }[];
  gaps: Gap[];
  grill: { log: GrillEntry[] };
  research: {
    route: "research" | "skip" | null;
    reason: string;
    queries: string[];
    competitors: Competitor[];
    stale: boolean;
    synthesis: {
      summary: string;
      table_stakes: string[];
      matrix: { feature: string; products: string[] }[];
      flow: string[];
      flow_basis: string;
    } | null;
  };
  innovation: {
    needs: { id: string; need: string; job: string }[];
    ideas: Idea[];
    design_directions: { name: string; mood: string; palette: string[] }[];
    originality_report: {
      passed: boolean;
      problems: { reason: string; idea?: string; direction?: string }[];
      text: { idea: string; similarity: number; closest: string }[];
      palettes: { direction: string; delta_e: number }[];
      adopt_share: number;
      limits: Record<string, number>;
    } | null;
  };
  questions: Question[];
  qa: { checks: Check[]; handoff: Check[]; handoff_comment: string; issues: { step: number; message: string }[] };
  client_rounds: {
    round: number;
    respondent: string;
    questions: Question[];
    answers: { question_id: string; answer: string }[];
  }[];
  baseline: { type: string; approved_by: string; assumptions: string[]; version: number } | null;
  prd: { markdown: string } | null;
  slices: Slice[];
  [key: string]: unknown;
}

export interface Brief {
  version: number;
  markdown: string;
  at: string;
  changelog: {
    summary?: string;
    changes?: { id: string; text: string; old_text: string | null; from: Status | null; to: Status }[];
  };
}

export interface OpenGate {
  name: GateId;
  payload: Record<string, unknown>;
  eventId: number;
}
