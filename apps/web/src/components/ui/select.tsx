"use client";

import { Check, ChevronDown } from "lucide-react";
import { Select as Radix } from "radix-ui";
import { cn } from "@/lib/utils";

export interface SelectOption {
  value: string;
  label: string;
  /** Second line in the open list, for options that look alike. */
  hint?: string;
  /** Draws a line above this option. */
  apart?: boolean;
}

/** A dropdown in the app's own colors. The browser's own list ignores the theme. */
export function Select({
  label,
  value,
  onChange,
  options,
  quiet,
  className,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: SelectOption[];
  /** No border until you point at it, for the top bar. */
  quiet?: boolean;
  className?: string;
}) {
  return (
    <Radix.Root value={value} onValueChange={onChange}>
      <Radix.Trigger
        aria-label={label}
        className={cn(
          "hover:bg-soft data-[state=open]:bg-soft inline-flex min-h-11 items-center justify-between gap-2 rounded-[10px] px-3 text-left transition-colors",
          !quiet && "border-control bg-field border",
          className,
        )}
      >
        <span className="min-w-0 truncate">
          <Radix.Value />
        </span>
        <Radix.Icon asChild>
          <ChevronDown aria-hidden className="text-muted size-4 shrink-0" />
        </Radix.Icon>
      </Radix.Trigger>
      <Radix.Portal>
        <Radix.Content
          position="popper"
          sideOffset={6}
          collisionPadding={12}
          className="fade-in border-line bg-card text-ink shadow-soft z-50 max-h-[min(28rem,var(--radix-select-content-available-height))] max-w-[calc(100vw-1.5rem)] min-w-(--radix-select-trigger-width) overflow-hidden rounded-xl border"
        >
          <Radix.Viewport className="p-1.5">
            {options.map((o) => (
              <div key={o.value} role="presentation">
                {o.apart && <Radix.Separator className="bg-line mx-1.5 my-1.5 h-px" />}
                <Radix.Item
                  value={o.value}
                  className="data-[highlighted]:bg-tint data-[highlighted]:text-accent flex min-h-10 cursor-pointer items-center gap-4 rounded-lg px-3 py-1.5 outline-none select-none"
                >
                  <span className="min-w-0 flex-1">
                    <Radix.ItemText>{o.label}</Radix.ItemText>
                    {o.hint && <span className="text-muted block text-sm">{o.hint}</span>}
                  </span>
                  <Radix.ItemIndicator>
                    <Check aria-hidden className="text-accent size-4" />
                  </Radix.ItemIndicator>
                </Radix.Item>
              </div>
            ))}
          </Radix.Viewport>
        </Radix.Content>
      </Radix.Portal>
    </Radix.Root>
  );
}
