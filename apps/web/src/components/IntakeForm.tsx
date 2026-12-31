"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Paperclip, Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";
import { DEFAULT_OPTIONS, RunOptions } from "@/components/hud/RunOptions";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ErrorNote, Field, inputClass } from "@/components/ui/form";
import { api } from "@/lib/api";
import { titleFrom } from "@/lib/title";

export const SAMPLE = "We need an app like Uber for dog groomers. Launch soon. Not too expensive.";
/** The demo plants two mistakes, so people can see them being caught. */
const DEMO_OPTIONS = { ...DEFAULT_OPTIONS, inject: ["fake_quote", "clone_idea"] };
const MAX_MB = 10;

const schema = z.object({
  raw_text: z.string().max(60_000, "Keep the message under 60,000 characters."),
  title: z.string().trim().max(120, "Use up to 120 characters."),
  client_name: z.string().max(120, "Use up to 120 characters."),
});
type Values = z.infer<typeof schema>;

const toBase64 = (file: File): Promise<string> =>
  new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(new Error(`${file.name} could not be read.`));
    reader.readAsDataURL(file);
  });

export function IntakeForm() {
  const router = useRouter();
  const [files, setFiles] = useState<File[]>([]);
  const [more, setMore] = useState(false);
  const [options, setOptions] = useState(DEFAULT_OPTIONS);
  const health = useQuery({ queryKey: ["health"], queryFn: api.health });
  const mock = health.data?.llm_mode === "mock";
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { raw_text: "", title: "", client_name: "" },
  });
  const { errors } = form.formState;
  const text = useWatch({ control: form.control, name: "raw_text" });
  const suggested = titleFrom(text, files[0]?.name);

  const start = useMutation({
    mutationFn: async (v: Values) => {
      const project = await api.createProject({
        ...v,
        title: v.title || titleFrom(v.raw_text, files[0]?.name),
        files: await Promise.all(files.map(async (f) => ({ name: f.name, content_base64: await toBase64(f) }))),
      });
      // The request is saved now. If the start fails, the project page offers to start it again.
      await api.startRun(project.id, options).catch(() => undefined);
      return project;
    },
    onSuccess: (project) => router.push(`/projects/${project.id}`),
  });
  const demo = useMutation({
    mutationFn: async () => {
      const project = await api.createProject({
        title: titleFrom(SAMPLE),
        client_name: "",
        raw_text: SAMPLE,
        files: [],
      });
      await api.startRun(project.id, DEMO_OPTIONS);
      return project;
    },
    onSuccess: (project) => router.push(`/projects/${project.id}?demo=1`),
  });
  const starting = start.isPending || start.isSuccess;
  const busy = starting || demo.isPending || demo.isSuccess;

  const submit = form.handleSubmit((v) => {
    if (!v.raw_text.trim() && !files.length) {
      form.setError("raw_text", { message: "Paste the client's message or add a file." }, { shouldFocus: true });
      return;
    }
    const big = files.find((f) => f.size > MAX_MB * 1024 * 1024);
    if (big) {
      form.setError("raw_text", { message: `${big.name} is larger than ${MAX_MB} MB.` });
      return;
    }
    start.mutate(v);
  });
  const message = errors.raw_text?.message;

  return (
    <div className="relative z-10 mt-auto flex flex-wrap items-end justify-between gap-x-10 gap-y-8 min-[1200px]:pt-24">
      <form onSubmit={(e) => void submit(e)} noValidate className="w-full max-w-[31.5rem]">
        <div className="border-control bg-field has-[textarea:focus-visible]:outline-focus shadow-soft rounded-2xl border has-[textarea:focus-visible]:outline-3 has-[textarea:focus-visible]:outline-offset-2">
          <label htmlFor="request" className="text-muted block px-5 pt-4 text-[0.95rem]">
            What did the client say?
          </label>
          <textarea
            id="request"
            rows={3}
            aria-invalid={message ? true : undefined}
            aria-describedby={message ? "request-error" : undefined}
            className="block w-full resize-none bg-transparent px-5 pt-1.5 pb-1 text-xl leading-snug outline-none"
            {...form.register("raw_text")}
          />
          <div className="flex items-center gap-2 p-2.5">
            <label className="has-focus-visible:outline-focus text-muted hover:bg-soft inline-flex min-h-11 min-w-0 cursor-pointer items-center gap-2 rounded-lg px-2.5 has-focus-visible:outline-3">
              <Paperclip aria-hidden className="size-4.5 shrink-0" strokeWidth={1.75} />
              <span className="truncate">{files.length ? files.map((f) => f.name).join(", ") : "Add files"}</span>
              <input
                type="file"
                multiple
                aria-label={`Files. PDF, Word, text or Markdown, up to ${MAX_MB} MB each.`}
                accept=".pdf,.docx,.txt,.md"
                className="sr-only"
                onChange={(e) => setFiles([...(e.target.files ?? [])])}
              />
            </label>
            <Button type="submit" className="ml-auto min-h-12 px-5 text-base" disabled={busy}>
              {starting ? "Starting…" : "Start the factory"}
            </Button>
          </div>
        </div>
        {message && (
          <p id="request-error" role="alert" className="text-danger mt-3 font-medium">
            {message}
          </p>
        )}
        <div className="mt-2 flex gap-6">
          <button
            type="button"
            className="min-h-11 font-medium underline decoration-1 underline-offset-[5px]"
            onClick={() => form.setValue("raw_text", SAMPLE, { shouldValidate: true })}
          >
            Use the example request
          </button>
          <button
            type="button"
            className="min-h-11 font-medium underline decoration-1 underline-offset-[5px]"
            onClick={() => setMore(true)}
          >
            More options
          </button>
        </div>
        <ErrorNote error={start.error ?? demo.error} />
      </form>
      <Dialog
        open={more}
        onOpenChange={setMore}
        title="More options"
        footer={<Button onClick={() => setMore(false)}>Done</Button>}
      >
        <div className="space-y-5">
          <Field label="Project name" hint={`Leave it empty to use “${suggested}”.`}>
            {(p) => (
              <input {...p} className={inputClass} maxLength={120} autoComplete="off" {...form.register("title")} />
            )}
          </Field>
          <Field label="Client name (optional)">
            {(p) => (
              <input
                {...p}
                className={inputClass}
                maxLength={120}
                autoComplete="off"
                {...form.register("client_name")}
              />
            )}
          </Field>
          <RunOptions value={options} onChange={setOptions} mock={mock} />
        </div>
      </Dialog>
      <div className="flex flex-wrap items-center gap-x-8 gap-y-4 min-[1200px]:pb-12">
        <p className="max-w-[21rem] text-[1.05rem]">
          You approve every step. Each confirmed requirement keeps proof of who said it.
        </p>
        {mock && (
          <div>
            <Button variant="outline" className="min-h-12 px-5 text-base" disabled={busy} onClick={() => demo.mutate()}>
              <Play aria-hidden className="size-4" />{" "}
              {demo.isPending || demo.isSuccess ? "Starting…" : "Watch the demo"}
            </Button>
            <p className="text-muted mt-2 text-sm">Uses sample data, no AI service</p>
          </div>
        )}
      </div>
    </div>
  );
}
