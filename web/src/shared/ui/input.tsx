import { Input as BaseInput } from "@base-ui/react/input";
import type { ComponentProps } from "react";

import { cx } from "./class-names";

export const inputClassName = cx(
  "h-9 w-full rounded-control border border-border bg-background/50 px-3 text-sm shadow-[inset_0_1px_2px_rgb(0_0_0/0.1)] transition-[border-color,box-shadow,background-color] duration-150 motion-reduce:transition-none",
  "not-data-disabled:hover:border-muted/60",
  "focus:border-primary focus:bg-surface focus:shadow-[inset_0_1px_2px_rgb(0_0_0/0.1),0_0_0_3px_color-mix(in_oklch,var(--color-primary)_18%,transparent)] focus:outline-none",
  "placeholder:text-muted data-invalid:border-danger data-disabled:opacity-50",
);

export type InputProps = Omit<ComponentProps<typeof BaseInput>, "className"> & {
  className?: string;
};

export function Input({ className, ...props }: InputProps) {
  return <BaseInput className={cx(inputClassName, className)} {...props} />;
}
