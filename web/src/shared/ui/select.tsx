"use client";

import { Field as BaseField } from "@base-ui/react/field";
import { Select as BaseSelect } from "@base-ui/react/select";
import { Check, ChevronDown } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";

export function SelectRoot<Value, Multiple extends boolean | undefined = false>({
  modal = false,
  ...props
}: BaseSelect.Root.Props<Value, Multiple>) {
  return <BaseSelect.Root modal={modal} {...props} />;
}

export const SelectValue = BaseSelect.Value;

export type SelectOption = {
  value: string;
  label: string;
  disabled?: boolean;
};

export type SelectTriggerProps = Omit<ComponentProps<typeof BaseSelect.Trigger>, "className"> & {
  className?: string;
};

/** Styled button trigger that opens the Base UI select popup. */
export function SelectTrigger({ className, children, ...props }: SelectTriggerProps) {
  const hasCustomWidth = className ? /\bw-\S+/.test(className) : false;
  return (
    <BaseSelect.Trigger
      className={cx(
        "h-9 rounded-control border border-border bg-background/50 px-3 text-sm shadow-[inset_0_1px_2px_rgb(0_0_0/0.1)] transition-[border-color,box-shadow,background-color] duration-150 motion-reduce:transition-none",
        !hasCustomWidth && "w-full",
        "flex cursor-pointer items-center justify-between gap-2 text-left",
        "not-data-disabled:hover:border-muted/60 not-data-disabled:hover:bg-surface/80 data-popup-open:border-primary data-popup-open:bg-surface data-popup-open:shadow-[inset_0_1px_2px_rgb(0_0_0/0.1),0_0_0_3px_color-mix(in_oklch,var(--color-primary)_18%,transparent)] data-invalid:border-danger",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        "data-placeholder:text-muted",
        className,
      )}
      {...props}
    >
      <span className="min-w-0 flex-1 truncate">{children}</span>
      <BaseSelect.Icon className="shrink-0 text-muted">
        <ChevronDownIcon />
      </BaseSelect.Icon>
    </BaseSelect.Trigger>
  );
}

export type SelectContentProps = Omit<ComponentProps<typeof BaseSelect.Popup>, "className"> & {
  className?: string;
};

/** Positioned dropdown popup matching the trigger width and theme tokens. */
export function SelectContent({ className, children, ...props }: SelectContentProps) {
  return (
    <BaseSelect.Portal>
      <BaseSelect.Positioner
        align="start"
        sideOffset={4}
        alignItemWithTrigger={false}
        className="z-50"
      >
        <BaseSelect.Popup
          className={cx(
            "max-h-(--available-height) min-w-(--anchor-width) max-w-(--available-width)",
            "overflow-y-auto rounded-control border border-border bg-surface p-1 shadow-md outline-hidden",
            "origin-(--transform-origin) transition-[transform,scale,opacity] duration-120 ease-out",
            "data-starting-style:scale-95 data-starting-style:opacity-0",
            "data-ending-style:scale-95 data-ending-style:opacity-0",
            "data-instant:transition-none motion-reduce:transition-none",
            className,
          )}
          {...props}
        >
          <BaseSelect.List className="outline-hidden">{children}</BaseSelect.List>
        </BaseSelect.Popup>
      </BaseSelect.Positioner>
    </BaseSelect.Portal>
  );
}

export type SelectItemProps = Omit<ComponentProps<typeof BaseSelect.Item>, "className"> & {
  className?: string;
};

/** Single selectable option row inside `SelectContent`. */
export function SelectItem({ className, children, ...props }: SelectItemProps) {
  return (
    <BaseSelect.Item
      className={cx(
        "flex cursor-pointer items-center justify-between gap-2 rounded-control px-2.5 py-1.5 text-sm outline-hidden select-none",
        "data-highlighted:bg-background data-selected:font-medium",
        "data-disabled:cursor-not-allowed data-disabled:opacity-50",
        className,
      )}
      {...props}
    >
      <BaseSelect.ItemText className="min-w-0 flex-1 truncate">{children}</BaseSelect.ItemText>
      <BaseSelect.ItemIndicator className="shrink-0 text-primary">
        <CheckIcon />
      </BaseSelect.ItemIndicator>
    </BaseSelect.Item>
  );
}

export type SelectFieldProps = {
  label: ReactNode;
  description?: ReactNode;
  options: readonly SelectOption[];
  name?: string;
  /** Controlled value; `null` means nothing chosen yet, so the placeholder shows. */
  value?: string | null;
  defaultValue?: string;
  onValueChange?: (value: string) => void;
  onOpenChange?: (open: boolean) => void;
  placeholder?: string;
  required?: boolean;
  disabled?: boolean;
  invalid?: boolean;
  className?: string;
};

/** Labelled dropdown backed by Base UI `Select`; participates in native `FormData` via `name`. */
export function SelectField(props: SelectFieldProps) {
  const { label, description, options, name, value, defaultValue, onValueChange, onOpenChange } =
    props;
  const { placeholder, required, disabled, invalid, className } = props;
  const labelByValue = new Map(options.map((option) => [option.value, option.label]));
  return (
    <BaseField.Root
      name={name}
      disabled={disabled}
      invalid={invalid}
      className={cx("flex flex-col gap-1.5", className)}
    >
      <BaseField.Label className="text-sm font-medium">{label}</BaseField.Label>
      <SelectRoot<string>
        name={name}
        items={options}
        value={value}
        defaultValue={defaultValue}
        onValueChange={(next) => next !== null && onValueChange?.(next)}
        onOpenChange={onOpenChange}
        required={required}
        disabled={disabled}
      >
        <SelectTrigger>
          <SelectValue placeholder={placeholder}>
            {(selected: string | null) =>
              selected === null ? (placeholder ?? "") : (labelByValue.get(selected) ?? selected)
            }
          </SelectValue>
        </SelectTrigger>
        <SelectContent>
          {options.map((option) => (
            <SelectItem key={option.value} value={option.value} disabled={option.disabled}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </SelectRoot>
      {description ? (
        <BaseField.Description className="text-xs text-muted">{description}</BaseField.Description>
      ) : null}
    </BaseField.Root>
  );
}

function ChevronDownIcon() {
  return <ChevronDown size={16} aria-hidden="true" />;
}

function CheckIcon() {
  return <Check size={14} aria-hidden="true" />;
}
