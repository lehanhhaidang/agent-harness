"use client";

import { Combobox } from "@base-ui/react/combobox";
import { Check, ChevronDown, Search } from "lucide-react";
import type { ReactNode } from "react";

import { cx } from "./class-names";

export type SearchOption = {
  value: string;
  label: string;
  /** A second line that is searched too. */
  hint?: string;
};
export type SearchGroup = { label: string; items: SearchOption[] };

export type SearchSelectProps = {
  /** Read out when no visible label names the control. */
  label?: string;
  groups: readonly SearchGroup[];
  value: string;
  onValueChange: (value: string) => void;
  placeholder: string;
  searchPlaceholder: string;
  /** Shown when the search matches nothing. */
  empty: ReactNode;
  disabled?: boolean;
};

/** Finds every word of the query in an option's label, value or hint. */
export function matchesOption(option: SearchOption, query: string): boolean {
  const text = [option.label, option.value, option.hint ?? ""].join(" ").toLowerCase();
  return query
    .toLowerCase()
    .trim()
    .split(/\s+/)
    .every((word) => text.includes(word));
}

/** A select for long lists: only listed values can be chosen, found by typing inside the popup. */
export function SearchSelect(props: SearchSelectProps) {
  const { groups, value, onValueChange, disabled } = props;
  const all = groups.flatMap((group) => group.items);
  // A value that is no longer offered still shows, so opening the form never hides what is saved.
  const chosen = value
    ? (all.find((option) => option.value === value) ?? { value, label: value })
    : null;
  return (
    <Combobox.Root<SearchOption>
      items={groups}
      value={chosen}
      onValueChange={(next) => next && onValueChange(next.value)}
      isItemEqualToValue={(a, b) => a.value === b.value}
      itemToStringLabel={(option) => option.label}
      filter={matchesOption}
      disabled={disabled}
      autoHighlight
    >
      <Combobox.Trigger
        aria-label={props.label}
        className={cx(
          "flex min-h-9 w-full cursor-pointer items-center justify-between gap-2 rounded-control border border-border bg-background/50 px-3 py-1.5 text-left text-sm",
          "transition-[border-color,background-color] duration-150 motion-reduce:transition-none",
          "not-data-disabled:hover:border-muted/60 data-popup-open:border-primary data-popup-open:bg-surface",
          "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        )}
      >
        <span className={cx("min-w-0 flex-1 truncate", !chosen && "text-muted")}>
          {chosen?.label ?? props.placeholder}
        </span>
        <ChevronDown size={15} aria-hidden="true" className="shrink-0 text-muted" />
      </Combobox.Trigger>
      <Combobox.Portal>
        <Combobox.Positioner align="start" sideOffset={4} className="z-50">
          <Combobox.Popup className="flex max-h-[min(24rem,var(--available-height))] w-(--anchor-width) min-w-64 max-w-(--available-width) flex-col rounded-control border border-border bg-surface shadow-md outline-hidden">
            <div className="flex items-center gap-2 border-b border-border px-3">
              <Search size={14} aria-hidden="true" className="shrink-0 text-muted" />
              <Combobox.Input
                aria-label={props.searchPlaceholder}
                placeholder={props.searchPlaceholder}
                className="h-9 min-w-0 flex-1 bg-transparent text-sm outline-none"
              />
            </div>
            <Combobox.Empty className="px-3 py-4 text-sm text-muted empty:hidden">
              {props.empty}
            </Combobox.Empty>
            <Combobox.List className="min-h-0 overflow-y-auto p-1 outline-hidden empty:hidden">
              {(group: SearchGroup) => (
                <Combobox.Group key={group.label} items={group.items}>
                  <Combobox.GroupLabel className="px-2.5 pt-2 pb-1 text-xs font-semibold text-muted">
                    {group.label}
                  </Combobox.GroupLabel>
                  <Combobox.Collection>
                    {(option: SearchOption) => (
                      <Combobox.Item
                        key={option.value}
                        value={option}
                        className="flex cursor-pointer items-center gap-2 rounded-control px-2.5 py-1.5 text-sm outline-hidden select-none data-highlighted:bg-foreground/8 data-selected:font-medium"
                      >
                        <span className="min-w-0 flex-1">
                          <span className="block truncate">{option.label}</span>
                          {option.hint ? (
                            <span className="line-clamp-2 text-xs font-normal text-muted">
                              {option.hint}
                            </span>
                          ) : null}
                        </span>
                        <Combobox.ItemIndicator className="shrink-0 text-primary">
                          <Check size={14} aria-hidden="true" />
                        </Combobox.ItemIndicator>
                      </Combobox.Item>
                    )}
                  </Combobox.Collection>
                </Combobox.Group>
              )}
            </Combobox.List>
          </Combobox.Popup>
        </Combobox.Positioner>
      </Combobox.Portal>
    </Combobox.Root>
  );
}
