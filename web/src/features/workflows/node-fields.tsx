"use client";

import { Plus, Trash2 } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button, CheckboxField, Input, SelectField, type SelectOption } from "@/shared/ui";

import { type FieldIssue, useLeaveSetting } from "./field-issues";
import { VariableInput } from "./variable-input";

/**
 * A labelled row of the settings panel, with the setting's problem under it. `data-setting` tells the panel which
 * setting the admin leaves when focus moves out of the row.
 */
export function Row({
  label,
  hint,
  issue,
  children,
}: {
  label: string;
  hint?: string;
  issue?: FieldIssue;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5" data-setting={issue?.setting}>
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint ? <span className="text-xs text-muted">{hint}</span> : null}
      <IssueText issue={issue} />
    </div>
  );
}

function IssueText({ issue }: { issue?: FieldIssue }) {
  return issue?.message ? (
    <span role="alert" className="text-xs text-danger">
      {issue.message}
    </span>
  ) : null;
}

export function TextSetting({
  label,
  value,
  variables,
  onChange,
  multiline,
  issue,
  hint,
  inputKey,
}: {
  label: string;
  value: unknown;
  variables: string[];
  onChange: (value: string) => void;
  multiline?: boolean;
  issue?: FieldIssue;
  hint?: string;
  /** Changes when another node is shown, so the editor starts from that node's text. */
  inputKey: string;
}) {
  return (
    <Row label={label} hint={hint} issue={issue}>
      <VariableInput
        key={inputKey}
        value={typeof value === "string" ? value : ""}
        variables={variables}
        onChange={onChange}
        multiline={multiline}
        invalid={Boolean(issue?.message)}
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
  issue,
}: {
  label: string;
  value: unknown;
  options: SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
  issue?: FieldIssue;
}) {
  const { t } = useTranslation();
  const leave = useLeaveSetting();
  return (
    <div className="flex flex-col gap-1.5" data-setting={issue?.setting}>
      <SelectField
        label={label}
        options={options}
        // Always controlled: `null` until something is chosen, so the select never switches modes.
        value={typeof value === "string" && value ? value : null}
        placeholder={placeholder ?? t("workflows.choose")}
        onValueChange={(next) => {
          onChange(next);
          // Choosing commits the value: its problem, if any, shows now (and a fixed one is gone already).
          if (issue) leave(issue.setting);
        }}
      />
      <IssueText issue={issue} />
    </div>
  );
}

export function NumberSetting({
  label,
  value,
  min,
  max,
  step,
  onChange,
  issue,
}: {
  label: string;
  value: unknown;
  min: number;
  max: number;
  step?: number;
  onChange: (value: number) => void;
  issue?: FieldIssue;
}) {
  return (
    <Row label={label} issue={issue}>
      <Input
        type="number"
        min={min}
        max={max}
        step={step}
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
  keyOf,
}: {
  items: Item[];
  render: (item: Item, change: (next: Item) => void, index: number) => ReactNode;
  onChange: (items: Item[]) => void;
  blank: Item | (() => Item);
  keyOf?: (item: Item, index: number) => string | number;
}) {
  const { t } = useTranslation();
  const makeBlank = () => (typeof blank === "function" ? (blank as () => Item)() : blank);
  return (
    <div className="flex flex-col gap-2">
      {items.map((item, index) => (
        // oxlint-disable-next-line react/no-array-index-key -- callers without stable IDs fall back to position
        <div
          key={keyOf ? keyOf(item, index) : index}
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
      <Button variant="secondary" onClick={() => onChange([...items, makeBlank()])}>
        <Plus size={14} aria-hidden="true" />
        {t("workflows.addRow")}
      </Button>
    </div>
  );
}
