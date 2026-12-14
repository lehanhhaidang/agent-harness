"use client";

import { Switch as BaseSwitch } from "@base-ui/react/switch";
import type { ComponentProps } from "react";

import { cx } from "./class-names";

export type SwitchProps = Omit<ComponentProps<typeof BaseSwitch.Root>, "className" | "children"> & {
  className?: string;
};

/** Tactile pill toggle built on Base UI `Switch` with inset track depth and spring thumb motion. */
export function Switch({ className, ...props }: SwitchProps) {
  return (
    <BaseSwitch.Root
      className={cx(
        "group/switch inline-flex h-5.5 w-10 shrink-0 cursor-pointer items-center rounded-full border border-border bg-background/90 p-0.5",
        "shadow-[inset_0_1px_2px_rgb(0_0_0/0.22)] transition-[background-color,border-color,box-shadow] duration-200 motion-reduce:transition-none",
        "not-data-disabled:hover:border-muted/65",
        "data-checked:border-primary data-checked:bg-primary data-checked:shadow-[inset_0_1px_0_rgb(255_255_255/0.22),0_0_0_3px_color-mix(in_oklch,var(--color-primary)_16%,transparent)]",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <BaseSwitch.Thumb
        className={cx(
          "block size-4 rounded-full bg-foreground/85 shadow-[0_1px_3px_rgb(0_0_0/0.35),inset_0_1px_0_rgb(255_255_255/0.3)]",
          "transition-[transform,width,background-color] duration-200 ease-[cubic-bezier(0.34,1.56,0.64,1)] motion-reduce:transition-none",
          "group-active/switch:w-4.5 data-checked:translate-x-4.5 data-checked:bg-primary-foreground data-checked:group-active/switch:translate-x-4",
        )}
      />
    </BaseSwitch.Root>
  );
}
