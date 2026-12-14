import { Button as BaseButton } from "@base-ui/react/button";
import type { ComponentProps } from "react";

import { cx } from "./class-names";

const variants = {
  primary: cx(
    "border border-primary/80 bg-gradient-to-b from-primary/95 to-primary text-primary-foreground",
    "shadow-[inset_0_1px_0_rgb(255_255_255/0.22),0_1px_2px_rgb(0_0_0/0.2)]",
    "not-data-disabled:hover:brightness-110 not-data-disabled:hover:shadow-[inset_0_1px_0_rgb(255_255_255/0.26),0_2px_6px_color-mix(in_oklch,var(--color-primary)_35%,transparent)]",
  ),
  secondary: cx(
    "border border-border bg-surface text-foreground",
    "shadow-[inset_0_1px_0_rgb(255_255_255/0.07),0_1px_2px_rgb(0_0_0/0.08)]",
    "not-data-disabled:hover:border-muted/55 not-data-disabled:hover:bg-foreground/4",
  ),
  ghost:
    "text-muted not-data-disabled:hover:bg-foreground/6 not-data-disabled:hover:text-foreground",
  danger: cx(
    "border border-danger/80 bg-gradient-to-b from-danger/95 to-danger text-danger-foreground",
    "shadow-[inset_0_1px_0_rgb(255_255_255/0.22),0_1px_2px_rgb(0_0_0/0.2)]",
    "not-data-disabled:hover:brightness-110 not-data-disabled:hover:shadow-[inset_0_1px_0_rgb(255_255_255/0.26),0_2px_6px_color-mix(in_oklch,var(--color-danger)_35%,transparent)]",
  ),
} as const;

export type ButtonVariant = keyof typeof variants;

export type ButtonProps = Omit<ComponentProps<typeof BaseButton>, "className"> & {
  variant?: ButtonVariant;
  className?: string;
};

export function Button({ variant = "primary", className, type = "button", ...props }: ButtonProps) {
  return (
    <BaseButton
      type={type}
      className={cx(
        "inline-flex h-9 shrink-0 cursor-pointer items-center justify-center gap-2 rounded-control px-4 text-sm font-medium whitespace-nowrap select-none",
        "transition-[transform,filter,background-color,border-color,box-shadow,color] duration-150 motion-reduce:transition-none",
        "not-data-disabled:active:scale-[0.975] motion-reduce:active:scale-100",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        variants[variant],
        className,
      )}
      {...props}
    />
  );
}
