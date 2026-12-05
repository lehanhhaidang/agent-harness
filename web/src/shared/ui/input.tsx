import { Input as BaseInput } from "@base-ui/react/input";
import type { ComponentProps } from "react";

import { cx } from "./class-names";

export const inputClassName = cx(
  "h-9 w-full rounded-control border border-border bg-surface px-3 text-sm transition-colors motion-reduce:transition-none",
  "not-data-disabled:hover:border-muted/70",
  "placeholder:text-muted data-invalid:border-danger data-disabled:opacity-50",
);

export type InputProps = Omit<ComponentProps<typeof BaseInput>, "className"> & {
  className?: string;
};

export function Input({ className, ...props }: InputProps) {
  return <BaseInput className={cx(inputClassName, className)} {...props} />;
}
