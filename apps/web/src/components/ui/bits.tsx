import { Check as CheckIcon, X } from "lucide-react";
import type { ReactNode } from "react";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { STATUS, type Status } from "@/lib/status";
import type { Check } from "@/lib/types";

export function StatusChip({ status }: { status: Status }) {
  const { label, bg, fg, Icon } = STATUS[status];
  return (
    <span
      className="inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-sm font-medium whitespace-nowrap"
      style={{ background: bg, color: fg }}
    >
      <Icon aria-hidden className="size-3.5" />
      {label}
    </span>
  );
}

export function Checks({ checks }: { checks: Check[] }) {
  return (
    <ul className="space-y-1.5">
      {checks.map((c) => (
        <li key={c.id} className="flex gap-2">
          {c.passed ? (
            <CheckIcon aria-label="Passed" className="text-ok mt-0.5 size-5 shrink-0" />
          ) : (
            <X aria-label="Failed" className="text-danger mt-0.5 size-5 shrink-0" />
          )}
          <span>
            {c.label}
            {c.detail && <span className="text-danger block text-sm">{c.detail}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function Doc({ children }: { children: string }) {
  return (
    <div className="prose-doc">
      <Markdown remarkPlugins={[remarkGfm]}>{children}</Markdown>
    </div>
  );
}

export function Empty({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="mx-auto max-w-md py-20 text-center">
      <h2 className="text-2xl font-medium">{title}</h2>
      <p className="text-muted mt-2">{children}</p>
    </div>
  );
}

export function Heading({ children, note }: { children: ReactNode; note?: ReactNode }) {
  return (
    <div className="mb-3">
      <h2 className="text-[1.7rem] leading-tight font-medium tracking-[-0.025em]">{children}</h2>
      {note && <p className="text-muted mt-0.5">{note}</p>}
    </div>
  );
}
