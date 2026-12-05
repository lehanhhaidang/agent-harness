"use client";

import { Checkbox as BaseCheckbox } from "@base-ui/react/checkbox";
import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";

export type CheckboxProps = Omit<
  ComponentProps<typeof BaseCheckbox.Root>,
  "className" | "children"
> & {
  className?: string;
};

/** Styled Base UI checkbox with hover, checked, and disabled states; submits with `FormData`. */
export function Checkbox({ className, ...props }: CheckboxProps) {
  return (
    <BaseCheckbox.Root
      className={cx(
        "inline-flex size-4 shrink-0 cursor-pointer items-center justify-center rounded-sm border border-border bg-surface",
        "transition-colors motion-reduce:transition-none",
        "not-data-disabled:hover:border-primary/80 not-data-disabled:hover:bg-background",
        "group-hover/checkbox:not-data-disabled:border-primary/80 group-hover/checkbox:not-data-disabled:bg-background",
        "data-checked:border-primary data-checked:bg-primary data-checked:text-primary-foreground",
        "data-checked:not-data-disabled:hover:bg-primary data-checked:not-data-disabled:hover:opacity-90",
        "group-hover/checkbox:data-checked:not-data-disabled:bg-primary group-hover/checkbox:data-checked:not-data-disabled:opacity-90",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <BaseCheckbox.Indicator className="flex items-center justify-center text-current data-unchecked:hidden">
        <CheckIcon />
      </BaseCheckbox.Indicator>
    </BaseCheckbox.Root>
  );
}

export type CheckboxFieldProps = CheckboxProps & {
  label: ReactNode;
};

/** A Base UI checkbox paired with its clickable label. */
export function CheckboxField({ label, className, ...props }: CheckboxFieldProps) {
  return (
    <label
      className={cx(
        "group/checkbox inline-flex w-fit cursor-pointer items-center gap-2 text-sm select-none",
        "has-data-disabled:cursor-not-allowed has-data-disabled:opacity-60",
        className,
      )}
    >
      <Checkbox {...props} />
      <span>{label}</span>
    </label>
  );
}

function CheckIcon() {
  return (
    <svg width="12" height="12" viewBox="0 0 12 12" fill="none" aria-hidden="true">
      <path
        d="M2.5 6.2L4.8 8.5L9.5 3.5"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
