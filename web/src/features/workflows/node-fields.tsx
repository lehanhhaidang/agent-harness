"use client";

import { Plus, Trash2 } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button, CheckboxField, Input, SelectField, type SelectOption } from "@/shared/ui";

import { VariableInput } from "./variable-input";

/** A labelled row of the settings panel, with the setting's problem under it. */
export function Row({
  label,
  hint,
  problem,
  children,
}: {
  label: string;
  hint?: string;
  problem?: string | null;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint ? <span className="text-xs text-muted">{hint}</span> : null}
      {problem ? (
        <span role="alert" className="text-xs text-danger">
          {problem}
        </span>
      ) : null}
    </div>
  );
}

export function TextSetting({
  label,
  value,
  variables,
  onChange,
  multiline,
  problem,
  hint,
  inputKey,
}: {
  label: string;
  value: unknown;
  variables: string[];
  onChange: (value: string) => void;
  multiline?: boolean;
  problem?: string | null;
  hint?: string;
  /** Changes when another node is shown, so the editor starts from that node's text. */
  inputKey: string;
}) {
  return (
    <Row label={label} hint={hint} problem={problem}>
      <VariableInput
        key={inputKey}
        value={typeof value === "string" ? value : ""}
        variables={variables}
        onChange={onChange}
        multiline={multiline}
        invalid={Boolean(problem)}
      />
    </Row>
  );
}

export function ChoiceSetting({
  label,
  value,
  options,
  onChange,
  placeholder,
  problem,
}: {
  label: string;
  value: unknown;
  options: SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  problem?: string | null;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-1.5">
      <SelectField
        label={label}
        options={options}
        // Always controlled: `null` until something is chosen, so the select never switches modes.
        value={typeof value === "string" && value ? value : null}
        placeholder={placeholder ?? t("workflows.choose")}
        onValueChange={onChange}
      />
      {problem ? (
        <span role="alert" className="text-xs text-danger">
          {problem}
        </span>
      ) : null}
    </div>
  );
}

export function NumberSetting({
  label,
  value,
  min,
  max,
  onChange,
  problem,
}: {
  label: string;
  value: unknown;
  min: number;
  max: number;
  onChange: (value: number) => void;
  problem?: string | null;
}) {
  return (
    <Row label={label} problem={problem}>
      <Input
        type="number"
        min={min}
        max={max}
        value={typeof value === "number" ? value : ""}
        onChange={(event) => onChange(Number(event.target.value))}
      />
    </Row>
  );
}

export function FlagSetting({
  label,
  value,
  onChange,
}: {
  label: string;
  value: unknown;
  onChange: (value: boolean) => void;
}) {
  return <CheckboxField label={label} checked={value === true} onCheckedChange={onChange} />;
}

/** Rows that are added and removed, such as a Condition's rules or an End node's outputs. */
export function RowList<Item>({
  items,
  render,
  onChange,
  blank,
}: {
  items: Item[];
  render: (item: Item, change: (next: Item) => void, index: number) => ReactNode;
  onChange: (items: Item[]) => void;
  blank: Item;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-2">
      {items.map((item, index) => (
        // oxlint-disable-next-line react/no-array-index-key -- rows have no identity but their place
        <div
          key={index}
          className="flex items-start gap-2 rounded-control border border-border p-2"
        >
          <div className="flex min-w-0 flex-1 flex-col gap-2">
            {render(
              item,
              (next) => onChange(items.map((old, i) => (i === index ? next : old))),
              index,
            )}
          </div>
          <Button
            variant="ghost"
            aria-label={t("common.remove")}
            onClick={() => onChange(items.filter((_, i) => i !== index))}
          >
            <Trash2 size={14} aria-hidden="true" />
          </Button>
        </div>
      ))}
      <Button variant="secondary" onClick={() => onChange([...items, blank])}>
        <Plus size={14} aria-hidden="true" />
        {t("workflows.addRow")}
      </Button>
    </div>
  );
}
