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
  children: ReactNode;
};

/**
 * A section that stays folded until the admin needs it (progressive disclosure).
 * The panel stays mounted while closed, so form fields inside it still submit their values.
 */
export function Disclosure({ title, description, badge, defaultOpen, children }: DisclosureProps) {
  return (
    <Collapsible.Root
      defaultOpen={defaultOpen}
      className="rounded-panel border border-border bg-surface"
    >
      <Collapsible.Trigger
        className={cx(
          "group flex w-full cursor-pointer items-start justify-between gap-4 rounded-panel p-6 text-left",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary",
        )}
      >
        <span className="flex flex-col gap-1">
          <span className="flex flex-wrap items-center gap-2 text-lg font-semibold">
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
      <Collapsible.Panel keepMounted className="flex flex-col gap-6 px-6 pb-6 data-[closed]:hidden">
        {children}
      </Collapsible.Panel>
    </Collapsible.Root>
  );
}
