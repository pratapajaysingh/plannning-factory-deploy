"use client";

import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ErrorNote, Field, inputClass } from "@/components/ui/form";
import type { Competitor } from "@/lib/types";
import type { GateForm } from "./GateDialogs";

interface Row extends Competitor {
  key: number;
  selected: boolean;
}

export function Gate1Competitors({ payload, submit, busy, error }: GateForm) {
  const { candidates, min, max } = payload as unknown as { candidates: Competitor[]; min: number; max: number };
  const [rows, setRows] = useState<Row[]>(() => candidates.map((c, key) => ({ ...c, key, selected: key < max })));
  const [editing, setEditing] = useState<number | null>(null);
  const chosen = rows.filter((r) => r.selected);
  const set = (key: number, change: Partial<Row>): void =>
    setRows((all) => all.map((r) => (r.key === key ? { ...r, ...change } : r)));
  const add = (): void => {
    const key = Math.max(0, ...rows.map((r) => r.key + 1));
    setRows([...rows, { key, name: "", url: "https://", category: "", one_liner: "", selected: true }]);
    setEditing(key);
  };
  const valid = chosen.length >= min && chosen.length <= max;

  return (
    <div className="space-y-4">
      <ul className="divide-line border-line divide-y border-y">
        {rows.map((r) => (
          <li key={r.key} className="py-2">
            <div className="flex items-start gap-1">
              <label className="flex min-h-11 min-w-0 flex-1 cursor-pointer items-start gap-3 py-1.5">
                <input
                  type="checkbox"
                  className="accent-gate mt-0.5 size-5 shrink-0"
                  checked={r.selected}
                  onChange={(e) => set(r.key, { selected: e.target.checked })}
                />
                <span className="min-w-0">
                  <span className="font-medium">{r.name || "New product"}</span>
                  <span className="text-muted block text-sm">{r.fit_reason || r.one_liner || r.url}</span>
                </span>
              </label>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Edit ${r.name || "new product"}`}
                aria-expanded={editing === r.key}
                onClick={() => setEditing(editing === r.key ? null : r.key)}
              >
                <Pencil aria-hidden className="size-4" strokeWidth={1.75} />
              </Button>
            </div>
            {editing === r.key && (
              <div className="space-y-3 pt-1 pb-3 pl-8">
                <Field label="Name">
                  {(p) => (
                    <input
                      {...p}
                      className={inputClass}
                      value={r.name}
                      onChange={(e) => set(r.key, { name: e.target.value })}
                    />
                  )}
                </Field>
                <Field label="Web address">
                  {(p) => (
                    <input
                      {...p}
                      type="url"
                      className={inputClass}
                      value={r.url}
                      onChange={(e) => set(r.key, { url: e.target.value, fit_reason: undefined, one_liner: "" })}
                    />
                  )}
                </Field>
                <Button size="sm" variant="outline" onClick={() => setRows(rows.filter((x) => x.key !== r.key))}>
                  <Trash2 aria-hidden className="size-4" /> Remove
                </Button>
              </div>
            )}
          </li>
        ))}
      </ul>
      <Button size="sm" variant="outline" onClick={add}>
        <Plus aria-hidden className="size-4" /> Add a product
      </Button>
      <ErrorNote error={error} />
      <div className="sticky-actions">
        <Button
          variant="gate"
          disabled={!valid || busy}
          onClick={() =>
            submit({
              action: "approve",
              competitors: chosen.map(({ name, url, category, one_liner }) => ({ name, url, category, one_liner })),
            })
          }
        >
          {chosen.length ? `Approve ${chosen.length} products` : "No comparable product found. Continue"}
        </Button>
        {!valid && (
          <p role="status">
            Choose {min} to {max}
          </p>
        )}
      </div>
    </div>
  );
}
