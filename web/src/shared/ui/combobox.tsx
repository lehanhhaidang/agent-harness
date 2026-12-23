"use client";

import { Autocomplete } from "@base-ui/react/autocomplete";
import { Check, ChevronDown, X } from "lucide-react";
import {
  useRef,
  useState,
  type FocusEvent,
  type KeyboardEvent,
  type RefObject,
  type SyntheticEvent,
} from "react";

import { cx } from "./class-names";
import { inputClassName } from "./input";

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
 * A text input with a list of suggestions that also accepts any other text. Opening it shows every
 * option; the list narrows only once the user types. The list floats over the page, so it never
 * gives the dialog around it a scrollbar.
 */
export function ComboboxInput(props: ComboboxInputProps) {
  const { value, options, disabled, onValueChange, onSelectOption, onRemoveOption } = props;
  const [open, setOpen] = useState(false);
  const [typing, setTyping] = useState(false);
  const highlighted = useRef<string | undefined>(undefined);

  const query = typing ? value.trim().toLowerCase() : "";
  const custom = value.trim();
  const items = options.filter((item) => item.toLowerCase().includes(query));
  if (custom && !options.includes(custom)) items.push(custom);

  function changeOpen(next: boolean) {
    setOpen(next);
    if (!next) setTyping(false);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key !== "Enter" || !props.onCommit || (open && highlighted.current)) return;
    event.preventDefault();
    changeOpen(false);
    props.onCommit(value);
  }

  return (
    <Autocomplete.Root<string>
      items={items}
      mode="none"
      value={value}
      open={open && items.length > 0}
      onOpenChange={changeOpen}
      onItemHighlighted={(item) => {
        highlighted.current = item;
      }}
      onValueChange={(next, { reason }) => {
        // Nothing else may change the text: by default, Escape on a closed list clears it.
        if (reason === "input-change") {
          setTyping(true);
          onValueChange(next);
        } else if (reason === "item-press") {
          onValueChange(next);
          onSelectOption?.(next);
        }
      }}
      disabled={disabled}
      openOnInputClick
    >
      <div className="relative">
        <Autocomplete.Input
          ref={props.ref}
          name={props.name}
          maxLength={props.maxLength}
          placeholder={props.placeholder}
          className={cx(inputClassName, "pr-9")}
          onBlur={props.onBlur}
          onKeyDown={handleKeyDown}
        />
        <Autocomplete.Trigger
          tabIndex={-1}
          aria-label="Toggle options"
          className="group absolute inset-y-0 right-0 flex w-9 cursor-pointer items-center justify-center text-muted transition-colors hover:text-foreground disabled:cursor-not-allowed disabled:opacity-50"
        >
          <ChevronDown
            size={15}
            aria-hidden="true"
            className="transition-transform duration-150 ease-out group-data-popup-open:rotate-180 motion-reduce:transition-none"
          />
        </Autocomplete.Trigger>
      </div>
      <Autocomplete.Portal>
        <Autocomplete.Positioner align="start" sideOffset={4} className="z-50">
          <Autocomplete.Popup
            className={cx(
              "flex max-h-[min(15rem,var(--available-height))] w-(--anchor-width) flex-col",
              "rounded-control border border-border bg-surface shadow-md outline-hidden",
              "popup-fade",
            )}
          >
            <Autocomplete.List className="min-h-0 overflow-y-auto p-1 outline-hidden">
              {(item: string) => (
                <SuggestionRow
                  key={item}
                  item={item}
                  chosen={item === value}
                  listed={options.includes(item)}
                  onRemove={onRemoveOption}
                />
              )}
            </Autocomplete.List>
          </Autocomplete.Popup>
        </Autocomplete.Positioner>
      </Autocomplete.Portal>
    </Autocomplete.Root>
  );
}

type SuggestionRowProps = {
  item: string;
  chosen: boolean;
  /** Whether it is one of the options, or the text typed so far. */
  listed: boolean;
  onRemove?: (value: string) => void;
};

const stop = (event: SyntheticEvent) => event.stopPropagation();

function SuggestionRow({ item, chosen, listed, onRemove }: SuggestionRowProps) {
  return (
    <Autocomplete.Item
      value={item}
      className={cx(
        "flex cursor-pointer items-center justify-between gap-2 rounded-control px-2.5 py-2 outline-hidden select-none data-highlighted:bg-foreground/8",
        listed ? "text-sm" : "border-t border-border/60 text-xs text-muted",
        listed && chosen && "font-medium",
      )}
    >
      <span className="min-w-0 flex-1 truncate">
        {listed ? item : <>Use &ldquo;{item}&rdquo;</>}
      </span>
      {listed ? (
        <span className="flex shrink-0 items-center gap-1">
          {chosen ? <Check size={14} className="text-primary" aria-hidden="true" /> : null}
          {onRemove ? (
            <button
              type="button"
              tabIndex={-1}
              aria-label={`Remove ${item}`}
              // Removing an option must not choose it, nor take the focus from the input.
              onMouseDown={(event) => {
                event.preventDefault();
                event.stopPropagation();
                onRemove(item);
              }}
              onMouseUp={stop}
              onClick={stop}
              className="flex size-5 cursor-pointer items-center justify-center rounded text-muted transition-colors hover:bg-foreground/10 hover:text-danger"
            >
              <X size={13} aria-hidden="true" />
            </button>
          ) : null}
        </span>
      ) : null}
    </Autocomplete.Item>
  );
}
