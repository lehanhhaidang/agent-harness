"use client";

import { Switch as BaseSwitch } from "@base-ui/react/switch";
import type { ComponentProps } from "react";

import { cx } from "./class-names";

export type SwitchProps = Omit<ComponentProps<typeof BaseSwitch.Root>, "className" | "children"> & {
  className?: string;
};

/** Compact pill toggle built on Base UI `Switch`. */
export function Switch({ className, ...props }: SwitchProps) {
  return (
    <BaseSwitch.Root
      className={cx(
        "inline-flex h-5 w-9 shrink-0 cursor-pointer items-center rounded-full border border-border bg-background p-0.5",
        "transition-colors motion-reduce:transition-none",
        "not-data-disabled:hover:border-muted/80",
        "data-checked:border-primary data-checked:bg-primary data-checked:not-data-disabled:hover:opacity-90",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <BaseSwitch.Thumb
        className={cx(
          "block size-3.5 rounded-full bg-muted shadow-xs transition-transform motion-reduce:transition-none",
          "data-checked:translate-x-4 data-checked:bg-primary-foreground",
        )}
      />
    </BaseSwitch.Root>
  );
}
