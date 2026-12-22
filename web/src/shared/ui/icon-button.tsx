import { Button as BaseButton } from "@base-ui/react/button";
import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";
import { Tooltip } from "./tooltip";

const variants = {
  ghost:
    "text-muted not-data-disabled:hover:bg-foreground/6 not-data-disabled:hover:text-foreground aria-expanded:bg-foreground/6 aria-expanded:text-foreground aria-pressed:bg-foreground/8 aria-pressed:text-foreground",
  secondary:
    "border border-border bg-surface text-foreground shadow-[0_1px_2px_rgb(0_0_0/0.08)] not-data-disabled:hover:border-muted/55 not-data-disabled:hover:bg-background",
  primary:
    "border border-primary/80 bg-primary text-primary-foreground shadow-[0_1px_2px_rgb(0_0_0/0.2)] not-data-disabled:hover:brightness-110",
  danger: "text-muted not-data-disabled:hover:bg-danger/10 not-data-disabled:hover:text-danger",
} as const;

export type IconButtonProps = Omit<
  ComponentProps<typeof BaseButton>,
  "className" | "aria-label"
> & {
  /** What the button does: its accessible name and its tooltip. */
  label: string;
  /** Keyboard shortcut shown beside the tooltip. */
  shortcut?: string;
  /** Side the tooltip opens on. */
  side?: "top" | "right" | "bottom" | "left";
  variant?: keyof typeof variants;
  size?: "md" | "sm";
  className?: string;
  children: ReactNode;
};

/** A square button that only shows an icon; the label is always there for screen readers and on hover. */
export function IconButton({
  label,
  shortcut,
  side = "bottom",
  variant = "ghost",
  size = "md",
  className,
  type = "button",
  children,
  ...props
}: IconButtonProps) {
  return (
    <Tooltip label={label} shortcut={shortcut} side={side}>
      <BaseButton
        type={type}
        aria-label={label}
        className={cx(
          "inline-flex shrink-0 cursor-pointer items-center justify-center rounded-control select-none",
          "transition-[background-color,border-color,color,filter] duration-150 motion-reduce:transition-none",
          "data-disabled:cursor-not-allowed data-disabled:opacity-50",
          size === "sm" ? "size-7" : "size-9",
          variants[variant],
          className,
        )}
        {...props}
      >
        {children}
      </BaseButton>
    </Tooltip>
  );
}
