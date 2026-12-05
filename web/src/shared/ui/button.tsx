import { Button as BaseButton } from "@base-ui/react/button";
import type { ComponentProps } from "react";

import { cx } from "./class-names";

const variants = {
  primary: "bg-primary text-primary-foreground not-data-disabled:hover:opacity-90",
  secondary:
    "border border-border bg-surface text-foreground not-data-disabled:hover:border-muted/60 not-data-disabled:hover:bg-background",
  danger: "bg-danger text-danger-foreground not-data-disabled:hover:opacity-90",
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
        "inline-flex h-9 shrink-0 cursor-pointer items-center justify-center gap-2 rounded-control px-4 text-sm font-medium whitespace-nowrap",
        "transition-colors motion-reduce:transition-none",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        variants[variant],
        className,
      )}
      {...props}
    />
  );
}
