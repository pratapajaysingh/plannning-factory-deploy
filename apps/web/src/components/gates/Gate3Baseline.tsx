"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Controller, useForm, useWatch } from "react-hook-form";
import { z } from "zod";
import { StatusChip } from "@/components/ui/bits";
import { Button } from "@/components/ui/button";
import { Choice, ErrorNote, Field, inputClass } from "@/components/ui/form";
import type { Gap, Requirement } from "@/lib/types";
import type { GateForm } from "./GateDialogs";

interface Payload {
  confirmed: Requirement[];
  assumptions: Requirement[];
  open: Gap[];
  blockers: Gap[];
  version: number;
  errors?: string[];
}

const schema = z
  .object({
    action: z.enum(["client_approved", "provisional"]),
    approver: z.string().trim().min(1, "Enter the name of the person who approved it."),
    assumptions: z.string(),
  })
  .refine((v) => v.action === "client_approved" || v.assumptions.trim(), {
    path: ["assumptions"],
    message: "Name at least one assumption for a provisional baseline.",
  });
type Values = z.infer<typeof schema>;

export function Gate3Baseline({ payload, submit, busy, error }: GateForm) {
  const data = payload as unknown as Payload;
  const blocked = data.blockers.length > 0;
  const { register, control, handleSubmit, formState } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: {
      action: blocked ? "provisional" : "client_approved",
      approver: "",
      assumptions: [
        ...data.assumptions.map((r) => r.text),
        ...data.blockers.map((g) => `${g.title}: not answered yet`),
      ].join("\n"),
    },
  });
  const action = useWatch({ control, name: "action" });

  return (
    <form
      noValidate
      className="space-y-5"
      onSubmit={handleSubmit((v) =>
        submit({
          ...v,
          assumptions: v.assumptions
            .split("\n")
            .map((a) => a.trim())
            .filter(Boolean),
        }),
      )}
    >
      {data.errors?.map((message) => (
        <p role="alert" key={message}>
          {message}
        </p>
      ))}
      {blocked && (
        <p className="rounded-lg bg-[#40260e] px-4 py-3 text-[#ffc08a]">
          Still open after the client rounds: {data.blockers.map((g) => g.title.toLowerCase()).join(", ")}. You can go
          on with a provisional baseline.
        </p>
      )}
      <section>
        <h3 className="mb-1 font-medium">{data.confirmed.length} confirmed items</h3>
        <ul
          className="border-line divide-line max-h-[max(15rem,calc(100dvh-34rem))] divide-y overflow-y-auto border-y"
          tabIndex={0}
          aria-label="Confirmed items"
        >
          {data.confirmed.map((r) => (
            <li key={r.id} className="flex items-start justify-between gap-3 py-2.5">
              <span>{r.text}</span>
              <StatusChip status={r.status} />
            </li>
          ))}
        </ul>
      </section>
      {data.open.length > 0 && <p>Open, but not blocking: {data.open.map((g) => g.title.toLowerCase()).join(", ")}.</p>}
      <Controller
        control={control}
        name="action"
        render={({ field }) => (
          <Choice
            legend="Who approved this baseline?"
            value={field.value}
            onChange={field.onChange}
            options={[
              ...(blocked ? [] : [{ value: "client_approved" as const, label: "The client" }]),
              { value: "provisional" as const, label: "The PM, for now (provisional)" },
            ]}
          />
        )}
      />
      {action === "provisional" && (
        <Field
          label="Assumptions, one per line"
          hint="These go into the PRD as things to confirm."
          error={formState.errors.assumptions?.message}
        >
          {(p) => <textarea {...p} rows={4} className={inputClass} {...register("assumptions")} />}
        </Field>
      )}
      <Field label="Name of the approver" error={formState.errors.approver?.message}>
        {(p) => <input {...p} autoComplete="name" className={inputClass} {...register("approver")} />}
      </Field>
      <ErrorNote error={error} />
      <div className="sticky-actions">
        <Button type="submit" variant="gate" disabled={busy || !!data.errors?.length}>
          Approve the baseline
        </Button>
      </div>
    </form>
  );
}
