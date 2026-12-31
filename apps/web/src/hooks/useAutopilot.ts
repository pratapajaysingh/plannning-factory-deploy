"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { Competitor, Gap, OpenGate, Project, Requirement } from "@/lib/types";
import { useRunStore } from "@/store/useRunStore";

/** `questions` answers only the interview. `all` plays every person in the workflow, the client included. */
export type Autopilot = "off" | "questions" | "all";

const DEMO_NAME = "Demo player";

async function decide(runId: string, project: Project, gate: OpenGate): Promise<unknown> {
  const p = gate.payload;
  switch (gate.name) {
    case "grill": {
      const { qid, recommended } = p.question as { qid: string; recommended: string };
      return api.grill(runId, { qid, action: "answer", answer: recommended, has_authority: false });
    }
    case "gate1":
      return api.gate(runId, "gate1", {
        action: "approve",
        competitors: (p.candidates as Competitor[]).slice(0, p.max as number),
      });
    case "client": {
      const packet = await api.packet(project.client_token);
      return api.sendAnswers(project.client_token, {
        round: packet.round,
        respondent: DEMO_NAME,
        answers: packet.questions.map((q) => ({ question_id: q.id, answer: q.options[0] ?? "Yes, that is right." })),
        idea_decisions: packet.ideas.slice(0, 1).map((i) => ({ idea_id: i.id, decision: "accept" })),
        scope_changed: false,
      });
    }
    case "gate3": {
      const blockers = p.blockers as Gap[];
      return api.gate(runId, "gate3", {
        action: blockers.length ? "provisional" : "client_approved",
        approver: DEMO_NAME,
        assumptions: [
          ...(p.assumptions as Requirement[]).map((r) => r.text),
          ...blockers.map((g) => `${g.title}: not answered yet`),
        ],
      });
    }
    case "originality":
      return api.gate(runId, gate.name, { action: "drop" });
    default:
      return api.gate(runId, gate.name, { action: "approve" });
  }
}

const pause = (mode: Autopilot, gate: OpenGate): number =>
  mode === "questions" ? 500 : gate.name === "grill" ? 1600 : 3200;

/** Takes the suggested answer at each decision, slowly enough to follow. Returns an error message, or "". */
export function useAutopilot(mode: Autopilot, runId: string | null, project: Project): string {
  const gate = useRunStore((s) => s.view.gate);
  const [failed, setFailed] = useState({ gate: 0, message: "" });
  useEffect(() => {
    if (process.env.NEXT_PUBLIC_JUDGE_MODE === "true") return;
    if (!runId || !gate || mode === "off" || (mode === "questions" && gate.name !== "grill")) return;
    const still = (): boolean => useRunStore.getState().view.gate?.eventId === gate.eventId;
    let check: ReturnType<typeof setTimeout>;
    const timer = setTimeout(
      () => {
        decide(runId, project, gate).catch((e: Error) => {
          // Someone may have answered by hand at the same moment. That is not a problem.
          check = setTimeout(() => still() && setFailed({ gate: gate.eventId, message: e.message }), 1500);
        });
      },
      pause(mode, gate),
    );
    return () => {
      clearTimeout(timer);
      clearTimeout(check);
    };
  }, [mode, runId, project, gate]);
  return gate && failed.gate === gate.eventId ? failed.message : "";
}
