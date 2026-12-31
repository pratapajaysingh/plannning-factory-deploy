"use client";

import { Choice, Toggle } from "@/components/ui/form";
import type { RunOptions as Options } from "@/lib/api";

export const DEFAULT_OPTIONS: Options = { research: "auto", innovation: true, tech_review: true, inject: [] };

export const STRESS = [
  { id: "fake_quote", loop: "qa", label: "Fake client quote", hint: "The Extractor invents a quote. The Checker should catch it." },
  { id: "clone_idea", loop: "originality", label: "Copied idea", hint: "The Ideator copies a competitor. The Originality Guard should catch it." },
  { id: "horizontal_slice", loop: "handoff", label: "Useless first task", hint: "The Slicer writes “build the database”. Handoff QA should reject it." },
] as const; // prettier-ignore

export function RunOptions({
  value,
  onChange,
  mock,
}: {
  value: Options;
  onChange: (o: Options) => void;
  mock: boolean;
}) {
  const toggle = (id: string, on: boolean): void =>
    onChange({ ...value, inject: on ? [...value.inject, id] : value.inject.filter((x) => x !== id) });
  return (
    <div className="space-y-5">
      <Choice
        legend="Market research"
        value={value.research}
        onChange={(research) => onChange({ ...value, research })}
        options={[
          { value: "auto", label: "Auto" },
          { value: "on", label: "On" },
          { value: "off", label: "Off" },
        ]}
      />
      <div>
        <Toggle
          label="Suggest new ideas"
          hint="Needs market research."
          checked={value.innovation}
          disabled={value.research === "off"}
          onChange={(e) => onChange({ ...value, innovation: e.target.checked })}
        />
        <Toggle
          label="Ask my tech lead to approve the backlog"
          checked={value.tech_review}
          onChange={(e) => onChange({ ...value, tech_review: e.target.checked })}
        />
      </div>
      {mock && (
        <fieldset>
          <legend className="font-medium">Stress test</legend>
          <p className="text-muted mb-1 text-sm">Plant a mistake and watch the factory catch it.</p>
          {STRESS.map((s) => (
            <Toggle
              key={s.id}
              label={s.label}
              hint={s.hint}
              checked={value.inject.includes(s.id)}
              disabled={s.id === "clone_idea" && (value.research === "off" || !value.innovation)}
              onChange={(e) => toggle(s.id, e.target.checked)}
            />
          ))}
        </fieldset>
      )}
    </div>
  );
}
