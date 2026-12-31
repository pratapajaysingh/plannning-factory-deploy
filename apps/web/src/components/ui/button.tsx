import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

const styles = cva(
  "inline-flex min-h-11 items-center justify-center gap-2 rounded-[10px] px-4 text-[0.95rem] font-medium whitespace-nowrap transition-colors disabled:opacity-55",
  {
    variants: {
      variant: {
        primary: "bg-gate text-on-gate hover:bg-gate-light",
        gate: "bg-gate text-on-gate hover:bg-gate-light",
        outline: "border border-control bg-field text-ink hover:bg-soft",
        ghost: "text-ink hover:bg-soft",
      },
      size: { md: "", sm: "min-h-9 px-3 text-sm", icon: "size-11 px-0" },
    },
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export function Button({
  className,
  variant,
  size,
  type = "button",
  ...props
}: ComponentProps<"button"> & VariantProps<typeof styles>) {
  return <button type={type} className={cn(styles({ variant, size }), className)} {...props} />;
}
