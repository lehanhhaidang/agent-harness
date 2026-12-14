"use client";

import { Checkbox as BaseCheckbox } from "@base-ui/react/checkbox";
import { Check } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";

export type CheckboxProps = Omit<
  ComponentProps<typeof BaseCheckbox.Root>,
  "className" | "children"
> & {
  className?: string;
};

/** Tactile Base UI checkbox with inset depth, press feedback, and smooth tick reveal; submits with `FormData`. */
export function Checkbox({ className, ...props }: CheckboxProps) {
  return (
    <BaseCheckbox.Root
      className={cx(
        "inline-flex size-[17px] shrink-0 cursor-pointer items-center justify-center rounded-[5px] border border-muted/45 bg-surface",
        "shadow-[inset_0_1px_2px_rgb(0_0_0/0.14)] transition-[transform,background-color,border-color,box-shadow] duration-150 motion-reduce:transition-none",
        "not-data-disabled:active:scale-90 motion-reduce:active:scale-100",
        "not-data-disabled:hover:border-primary/80 group-hover/checkbox:not-data-disabled:border-primary/80",
        "data-checked:border-primary data-checked:bg-gradient-to-b data-checked:from-primary/95 data-checked:to-primary data-checked:text-primary-foreground data-checked:shadow-[inset_0_1px_0_rgb(255_255_255/0.22),0_1px_2px_rgb(0_0_0/0.16)]",
        "data-checked:not-data-disabled:hover:brightness-110 group-hover/checkbox:data-checked:not-data-disabled:brightness-110",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <BaseCheckbox.Indicator
        keepMounted
        className="flex scale-100 items-center justify-center text-current opacity-100 transition-[transform,opacity] duration-150 ease-[cubic-bezier(0.34,1.56,0.64,1)] data-unchecked:scale-50 data-unchecked:opacity-0 motion-reduce:transition-none"
      >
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
  return <Check size={12} strokeWidth={2.75} aria-hidden="true" />;
}
