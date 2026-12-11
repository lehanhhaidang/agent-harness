"use client";

import { Collapsible } from "@base-ui/react/collapsible";
import type { ReactNode } from "react";

import { cx } from "./class-names";

export type DisclosureProps = {
  title: ReactNode;
  description?: ReactNode;
  /** Short note shown beside the title while closed or open, such as "Needs attention". */
  badge?: ReactNode;
  /** Opens the section on first render; later toggles stay local UI state. */
  defaultOpen?: boolean;
  /** Controlled open state, for a form that opens the section when a field inside it is invalid. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  /** `panel` is a bordered page section; `inline` sits inside a form or dialog. */
  variant?: "panel" | "inline";
  children: ReactNode;
};

const STYLES = {
  panel: {
    root: "rounded-panel border border-border bg-surface",
    trigger: "rounded-panel p-6",
    title: "text-lg font-semibold",
    panel: "px-6 pb-6",
  },
  inline: {
    root: "border-t border-border pt-3",
    trigger: "rounded-control py-1",
    title: "text-sm font-medium",
    panel: "pt-3",
  },
} as const;

/**
 * A section that stays folded until the admin needs it (progressive disclosure).
 * The panel stays mounted while closed, so form fields inside it still submit their values.
 */
export function Disclosure({
  title,
  description,
  badge,
  defaultOpen,
  open,
  onOpenChange,
  variant = "panel",
  children,
}: DisclosureProps) {
  const style = STYLES[variant];
  return (
    <Collapsible.Root
      defaultOpen={defaultOpen}
      open={open}
      onOpenChange={onOpenChange ? (next) => onOpenChange(next) : undefined}
      className={style.root}
    >
      <Collapsible.Trigger
        className={cx(
          "group flex w-full cursor-pointer items-start justify-between gap-4 text-left",
          style.trigger,
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary",
        )}
      >
        <span className="flex flex-col gap-1">
          <span className={cx("flex flex-wrap items-center gap-2", style.title)}>
            {title}
            {badge ? (
              <span className="rounded-full border border-warning px-2 py-0.5 text-xs font-medium text-warning">
                {badge}
              </span>
            ) : null}
          </span>
          {description ? <span className="text-sm text-muted">{description}</span> : null}
        </span>
        <svg
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
          className="mt-1.5 shrink-0 text-muted transition-transform group-data-[panel-open]:rotate-180 motion-reduce:transition-none"
        >
          <path
            d="M4 6l4 4 4-4"
            stroke="currentColor"
            strokeWidth="1.6"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </Collapsible.Trigger>
      <Collapsible.Panel
        keepMounted
        className={cx("flex flex-col gap-6 data-[closed]:hidden", style.panel)}
      >
        {children}
      </Collapsible.Panel>
    </Collapsible.Root>
  );
}
