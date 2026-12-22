import { ChevronDown } from "lucide-react";
import type { ComponentProps } from "react";

import { cx } from "./class-names";

export type CompactSelectProps = Omit<ComponentProps<"select">, "aria-label" | "size"> & {
  /** Accessible name; a toolbar has no room for a visible label. */
  label: string;
};

/** A small native select for toolbars and panel headers, 28px high like a small button. */
export function CompactSelect({ label, className, children, ...props }: CompactSelectProps) {
  return (
    <span className={cx("relative inline-flex min-w-0", className)}>
      <select
        aria-label={label}
        className="h-7 w-full min-w-0 cursor-pointer appearance-none truncate rounded-control border border-border bg-surface pr-7 pl-2 text-xs text-foreground hover:border-muted/55 disabled:cursor-not-allowed disabled:opacity-50"
        {...props}
      >
        {children}
      </select>
      <ChevronDown
        size={14}
        aria-hidden="true"
        className="pointer-events-none absolute top-1/2 right-2 -translate-y-1/2 text-muted"
      />
    </span>
  );
}
