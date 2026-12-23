"use client";

import { Menu as BaseMenu } from "@base-ui/react/menu";
import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";

export const MenuRoot = BaseMenu.Root;
export const MenuTrigger = BaseMenu.Trigger;

export type MenuContentProps = Pick<
  ComponentProps<typeof BaseMenu.Positioner>,
  "align" | "side" | "anchor"
> & { children: ReactNode };

/** The popup of a menu, placed against its trigger or an explicit `anchor`. */
export function MenuContent({ align = "end", side, anchor, children }: MenuContentProps) {
  return (
    <BaseMenu.Portal>
      <BaseMenu.Positioner
        align={align}
        side={side}
        anchor={anchor}
        sideOffset={4}
        className="z-50"
      >
        <BaseMenu.Popup
          className={cx(
            "max-h-(--available-height) min-w-48 overflow-y-auto rounded-control border border-border bg-surface p-1 shadow-md outline-hidden",
            "popup-fade",
          )}
        >
          {children}
        </BaseMenu.Popup>
      </BaseMenu.Positioner>
    </BaseMenu.Portal>
  );
}

export type MenuItemProps = Omit<ComponentProps<typeof BaseMenu.Item>, "className"> & {
  icon?: ReactNode;
  /** Keyboard shortcut shown at the end of the row. */
  shortcut?: string;
  danger?: boolean;
};

export function MenuItem({ icon, shortcut, danger = false, children, ...props }: MenuItemProps) {
  return (
    <BaseMenu.Item
      className={cx(
        "flex cursor-pointer items-center gap-2.5 rounded-control px-2.5 py-1.5 text-sm outline-hidden select-none",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        danger ? "text-danger data-highlighted:bg-danger/10" : "data-highlighted:bg-foreground/6",
      )}
      {...props}
    >
      {icon ? (
        <span aria-hidden="true" className={cx("shrink-0", !danger && "text-muted")}>
          {icon}
        </span>
      ) : null}
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {shortcut ? <kbd className="font-mono text-xs text-muted">{shortcut}</kbd> : null}
    </BaseMenu.Item>
  );
}

export function MenuSeparator() {
  return <BaseMenu.Separator className="my-1 h-px bg-border" />;
}
