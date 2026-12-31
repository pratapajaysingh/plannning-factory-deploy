import { type ComponentProps, type ReactNode, useId } from "react";
import { cn } from "@/lib/utils";

export const inputClass =
  "w-full rounded-lg border border-control bg-field px-3 py-2.5 text-base text-ink placeholder:text-muted aria-[invalid=true]:border-danger";

/** Label, control, hint and error, wired together for screen readers. */
export function Field({
  label,
  hint,
  error,
  children,
}: {
  label: string;
  hint?: string;
  error?: string;
  children: (props: { id: string; "aria-describedby"?: string; "aria-invalid"?: boolean }) => ReactNode;
}) {
  const id = useId();
  const note = error ?? hint;
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 block font-medium">
        {label}
      </label>
      {children({ id, "aria-describedby": note ? `${id}-note` : undefined, "aria-invalid": error ? true : undefined })}
      {note && (
        <p
          id={`${id}-note`}
          role={error ? "alert" : undefined}
          className={cn("mt-1 text-sm", error ? "text-danger" : "text-muted")}
        >
          {note}
        </p>
      )}
    </div>
  );
}

export function Toggle({ label, hint, ...props }: { label: string; hint?: string } & ComponentProps<"input">) {
  return (
    <label className="flex cursor-pointer items-start gap-3 py-1.5">
      <input type="checkbox" className="accent-gate mt-0.5 size-5 shrink-0" {...props} />
      <span>
        <span className="font-medium">{label}</span>
        {hint && <span className="text-muted block text-sm">{hint}</span>}
      </span>
    </label>
  );
}

/** Pick one option. Radio buttons drawn as chips. */
export function Choice<T extends string>({
  legend,
  options,
  value,
  onChange,
  hideLegend,
}: {
  legend: string;
  options: { value: T; label: string }[];
  value: T | "";
  onChange: (value: T) => void;
  hideLegend?: boolean;
}) {
  const name = useId();
  return (
    <fieldset>
      <legend className={hideLegend ? "sr-only" : "mb-1.5 font-medium"}>{legend}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((o) => (
          <label
            key={o.value}
            className={cn(
              "has-focus-visible:outline-focus inline-flex min-h-10 cursor-pointer items-center rounded-lg border px-3.5 py-1.5 has-focus-visible:outline-3 has-focus-visible:outline-offset-2",
              value === o.value
                ? "border-gate bg-tint font-medium text-accent"
                : "border-control bg-field hover:border-ink",
            )}
          >
            <input
              type="radio"
              className="sr-only"
              name={name}
              checked={value === o.value}
              onChange={() => onChange(o.value)}
            />
            {o.label}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  return (
    <p role="alert" className="border-danger/40 text-danger rounded-lg border bg-alert px-3 py-2">
      {error instanceof Error ? error.message : String(error)}
    </p>
  );
}
