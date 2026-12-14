"use client";

import { Tooltip as BaseTooltip } from "@base-ui/react/tooltip";
import type { ReactElement, ReactNode } from "react";

import { cx } from "./class-names";

const DEFAULT_DELAY_MS = 250;

/** Shares hover warm-up across adjacent tooltips so gliding across a toolbar feels instant. */
export function TooltipProvider({
  delay = DEFAULT_DELAY_MS,
  children,
}: {
  delay?: number;
  children: ReactNode;
}) {
  return <BaseTooltip.Provider delay={delay}>{children}</BaseTooltip.Provider>;
}

export type TooltipProps = {
  /** Text or rich label shown in the popup. */
  label: ReactNode;
  /** Optional keyboard shortcut key shown beside the label, e.g. `[`. */
  shortcut?: string;
  side?: "top" | "right" | "bottom" | "left";
  sideOffset?: number;
  /** When true, renders `children` as-is with no tooltip (e.g. an already-expanded sidebar link). */
  disabled?: boolean;
  /** The single interactive element that opens the tooltip on hover or focus. */
  children: ReactElement;
};

/** Styled floating label built on Base UI Tooltip, replacing the slow native `title` attribute. */
export function Tooltip({
  label,
  shortcut,
  side = "top",
  sideOffset = 8,
  disabled = false,
  children,
}: TooltipProps) {
  if (disabled) return children;
  return (
    <BaseTooltip.Root>
      <BaseTooltip.Trigger render={children} />
      <BaseTooltip.Portal>
        <BaseTooltip.Positioner side={side} sideOffset={sideOffset} className="z-50">
          <BaseTooltip.Popup
            className={cx(
              "inline-flex items-center gap-2 rounded-control border border-border bg-surface px-2.5 py-1 text-xs font-medium text-foreground shadow-md",
              "origin-(--transform-origin) transition-[transform,scale,opacity] duration-120 ease-out",
              "data-starting-style:scale-95 data-starting-style:opacity-0",
              "data-ending-style:scale-95 data-ending-style:opacity-0",
              "data-instant:transition-none motion-reduce:transition-none",
            )}
          >
            <span>{label}</span>
            {shortcut ? (
              <kbd className="rounded border border-border bg-background px-1 font-mono text-[10px] leading-4 text-muted">
                {shortcut}
              </kbd>
            ) : null}
          </BaseTooltip.Popup>
        </BaseTooltip.Positioner>
      </BaseTooltip.Portal>
    </BaseTooltip.Root>
  );
}
