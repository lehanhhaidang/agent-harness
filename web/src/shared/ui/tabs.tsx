"use client";

import { Tabs as BaseTabs } from "@base-ui/react/tabs";
import type { ReactNode } from "react";

import { cx } from "./class-names";

export type TabItem = { value: string; label: ReactNode; content: ReactNode };

/** Accessible tabs built on Base UI `Tabs`: arrow keys move between tabs, one panel shows at a time. */
export function Tabs({
  items,
  value,
  onValueChange,
  label,
}: {
  items: readonly TabItem[];
  value: string;
  onValueChange: (value: string) => void;
  label: string;
}) {
  return (
    <BaseTabs.Root
      value={value}
      onValueChange={(next) => onValueChange(String(next))}
      className="flex flex-col gap-4"
    >
      <BaseTabs.List aria-label={label} className="flex flex-wrap gap-1 border-b border-border">
        {items.map((item) => (
          <BaseTabs.Tab
            key={item.value}
            value={item.value}
            className={cx(
              "-mb-px cursor-pointer border-b-2 border-transparent px-3 py-2 text-sm font-medium text-muted",
              "hover:text-foreground data-selected:border-primary data-selected:text-foreground",
            )}
          >
            {item.label}
          </BaseTabs.Tab>
        ))}
      </BaseTabs.List>
      {items.map((item) => (
        <BaseTabs.Panel key={item.value} value={item.value} className="flex flex-col gap-6">
          {item.content}
        </BaseTabs.Panel>
      ))}
    </BaseTabs.Root>
  );
}
