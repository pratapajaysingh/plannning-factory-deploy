"use client";

import { X } from "lucide-react";
import { Dialog as Radix } from "radix-ui";
import type { ReactNode } from "react";
import { useWide } from "@/hooks/useWide";
import { cn } from "@/lib/utils";

/** Space the panel takes beside the map, in pixels: 480 wide and 20 from the edge. The map keeps its focus in the space that is left. */
export const DOCK = 500;

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
  /** `dock` sits beside the map and leaves the page usable. On small screens it covers the page from the bottom. */
  kind?: "modal" | "dock";
  /** The title is a small label, because the content brings its own headline. */
  eyebrow?: boolean;
}

export function Dialog({ open, onOpenChange, title, description, children, footer, kind = "modal", eyebrow }: Props) {
  const wide = useWide(900);
  const dock = kind === "dock";
  const beside = dock && wide;
  return (
    <Radix.Root open={open} onOpenChange={onOpenChange} modal={!beside}>
      <Radix.Portal>
        {!beside && <Radix.Overlay className="fade-in fixed inset-0 z-40 bg-black/60" />}
        <Radix.Content
          {...(description ? {} : { "aria-describedby": undefined })}
          onInteractOutside={(e) => beside && e.preventDefault()}
          onOpenAutoFocus={(e) => {
            e.preventDefault();
            (e.currentTarget as HTMLElement).focus();
          }}
          tabIndex={-1}
          className={cn(
            "bg-card text-ink fixed flex flex-col overflow-hidden outline-none",
            dock
              ? "dock-in border-line min-[900px]:shadow-soft z-20 border min-[900px]:top-20 min-[900px]:right-5 min-[900px]:bottom-5 min-[900px]:w-120 min-[900px]:rounded-[20px] max-[899px]:inset-x-0 max-[899px]:bottom-0 max-[899px]:z-50 max-[899px]:h-[88dvh] max-[899px]:rounded-t-2xl"
              : "modal-in border-line shadow-soft border inset-x-3 top-1/2 z-50 mx-auto max-h-[min(92dvh,860px)] max-w-2xl -translate-y-1/2 rounded-2xl",
          )}
        >
          <header className={cn("flex items-start gap-3 px-6 pt-5", eyebrow ? "-mb-2" : "pb-3")}>
            <div className="min-w-0 flex-1">
              <Radix.Title
                className={cn(
                  eyebrow
                    ? "text-accent text-base font-semibold"
                    : "text-[1.6rem] leading-tight font-medium tracking-[-0.025em]",
                )}
              >
                {title}
              </Radix.Title>
              {description && <Radix.Description className="text-muted mt-1">{description}</Radix.Description>}
            </div>
            <Radix.Close
              aria-label="Close"
              className="hover:bg-soft -mt-1.5 -mr-2 grid size-11 shrink-0 place-items-center rounded-lg transition-colors"
            >
              <X aria-hidden className="size-5" strokeWidth={1.75} />
            </Radix.Close>
          </header>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-6 pt-1 pb-5">{children}</div>
          {footer && <footer className="border-line border-t px-6 py-4">{footer}</footer>}
        </Radix.Content>
      </Radix.Portal>
    </Radix.Root>
  );
}
