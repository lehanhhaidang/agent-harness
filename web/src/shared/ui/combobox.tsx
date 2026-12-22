"use client";

import { Check, ChevronDown, X } from "lucide-react";
import { useRef, useState, type FocusEvent, type KeyboardEvent, type RefObject } from "react";

import { cx } from "./class-names";
import { FieldControl } from "./field";

export type ComboboxInputProps = {
  ref?: RefObject<HTMLInputElement | null>;
  name?: string;
  value: string;
  options: readonly string[];
  disabled?: boolean;
  maxLength?: number;
  placeholder?: string;
  onValueChange: (value: string) => void;
  onSelectOption?: (value: string) => void;
  onRemoveOption?: (value: string) => void;
  onCommit?: (value: string) => void;
  onBlur?: (event: FocusEvent<HTMLInputElement>) => void;
};

/**
 * Reusable searchable dropdown input that also accepts arbitrary free-text values.
 * Opens all `options` immediately on focus or click and filters only once the user types,
 * with a smooth slide/fade transition matching `SelectContent`.
 */
export function ComboboxInput({
  ref,
  name,
  value,
  options,
  disabled,
  maxLength,
  placeholder,
  onValueChange,
  onSelectOption,
  onRemoveOption,
  onCommit,
  onBlur,
}: ComboboxInputProps) {
  const internalRef = useRef<HTMLInputElement>(null);
  const inputRef = ref ?? internalRef;
  const [open, setOpen] = useState(false);
  const [isFiltering, setIsFiltering] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);

  const query = isFiltering ? value.trim().toLowerCase() : "";
  const filtered = options.filter((item) => !query || item.toLowerCase().includes(query));
  const customValue = value.trim();
  const hasExact = options.includes(customValue);
  const isVisible = open && !disabled && (filtered.length > 0 || Boolean(customValue && !hasExact));

  function openAll() {
    if (disabled) return;
    setOpen(true);
    setIsFiltering(false);
    setActiveIndex(-1);
  }

  function close() {
    setOpen(false);
    setIsFiltering(false);
    setActiveIndex(-1);
  }

  function pick(item: string) {
    onValueChange(item);
    close();
    onSelectOption?.(item);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      if (!open) openAll();
      setActiveIndex((idx) => (filtered.length ? (idx + 1) % filtered.length : -1));
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      if (!open) openAll();
      setActiveIndex((idx) =>
        filtered.length ? (idx - 1 + filtered.length) % filtered.length : -1,
      );
      return;
    }
    if (event.key === "Escape" && open) {
      event.preventDefault();
      close();
      return;
    }
    if (event.key === "Enter") {
      if (open && activeIndex >= 0 && filtered[activeIndex]) {
        event.preventDefault();
        pick(filtered[activeIndex]);
        return;
      }
      if (onCommit) {
        event.preventDefault();
        close();
        onCommit(value);
      }
    }
  }

  return (
    <div className="relative">
      <FieldControl
        ref={inputRef}
        name={name}
        maxLength={maxLength}
        autoComplete="off"
        role="combobox"
        aria-expanded={isVisible}
        aria-autocomplete="list"
        className="pr-9"
        value={value}
        disabled={disabled}
        placeholder={placeholder}
        onFocus={openAll}
        onClick={openAll}
        onBlur={(event) => {
          close();
          onBlur?.(event);
        }}
        onChange={(event) => {
          onValueChange(event.target.value);
          setActiveIndex(-1);
          setOpen(true);
          setIsFiltering(true);
        }}
        onKeyDown={handleKeyDown}
      />
      <button
        type="button"
        tabIndex={-1}
        disabled={disabled}
        aria-label="Toggle options"
        onMouseDown={(event) => {
          event.preventDefault();
          if (open) {
            close();
          } else {
            inputRef.current?.focus();
            openAll();
          }
        }}
        className="absolute inset-y-0 right-0 flex w-9 cursor-pointer items-center justify-center text-muted transition-colors hover:text-foreground disabled:cursor-not-allowed disabled:opacity-50"
      >
        <ChevronDown
          size={15}
          aria-hidden="true"
          className={cx(
            "transition-transform duration-150 ease-out motion-reduce:transition-none",
            open && "rotate-180",
          )}
        />
      </button>
      <div
        aria-hidden={!isVisible}
        className={cx(
          "absolute top-full left-0 z-50 mt-1 w-full origin-top rounded-control border border-border bg-surface p-1 shadow-md outline-hidden",
          "transition-[display,translate,scale,opacity] transition-discrete duration-150 ease-out motion-reduce:transition-none",
          // Closed, it takes no room: a see-through list still gives the dialog around it a scrollbar.
          isVisible
            ? "block translate-y-0 scale-100 opacity-100 starting:-translate-y-1.5 starting:scale-[0.98] starting:opacity-0"
            : "pointer-events-none hidden -translate-y-1.5 scale-[0.98] opacity-0",
        )}
      >
        <ul role="listbox" className="max-h-60 overflow-y-auto outline-hidden">
          {filtered.map((item, idx) => {
            const isSelected = item === value;
            return (
              <li
                key={item}
                role="option"
                aria-selected={isSelected}
                onMouseDown={(event) => {
                  event.preventDefault();
                  pick(item);
                }}
                className={cx(
                  "flex cursor-pointer items-center justify-between gap-2 rounded-control px-2.5 py-2 text-sm transition-colors",
                  idx === activeIndex ? "bg-foreground/8 text-foreground" : "hover:bg-foreground/6",
                  isSelected && "font-medium",
                )}
              >
                <span className="min-w-0 flex-1 truncate">{item}</span>
                <span className="flex shrink-0 items-center gap-1">
                  {isSelected ? (
                    <Check size={14} className="text-primary" aria-hidden="true" />
                  ) : null}
                  {onRemoveOption ? (
                    <button
                      type="button"
                      tabIndex={-1}
                      aria-label={`Remove ${item}`}
                      onMouseDown={(event) => {
                        event.preventDefault();
                        event.stopPropagation();
                        onRemoveOption(item);
                      }}
                      className="flex size-5 cursor-pointer items-center justify-center rounded text-muted transition-colors hover:bg-foreground/10 hover:text-danger"
                    >
                      <X size={13} aria-hidden="true" />
                    </button>
                  ) : null}
                </span>
              </li>
            );
          })}
          {customValue && !hasExact ? (
            <li
              role="option"
              aria-selected={false}
              onMouseDown={(event) => {
                event.preventDefault();
                pick(customValue);
              }}
              className="flex cursor-pointer items-center justify-between gap-2 rounded-control border-t border-border/60 px-2.5 py-2 text-xs text-muted transition-colors hover:bg-foreground/6 hover:text-foreground"
            >
              <span className="min-w-0 truncate">Use &ldquo;{customValue}&rdquo;</span>
            </li>
          ) : null}
        </ul>
      </div>
    </div>
  );
}
