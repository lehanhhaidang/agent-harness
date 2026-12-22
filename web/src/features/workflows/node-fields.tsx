"use client";

import { Plus, Trash2 } from "lucide-react";
import { type ComponentProps, type ReactNode, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Button,
  CheckboxField,
  Field,
  Input,
  SelectField,
  type SelectOption,
  TextareaField,
} from "@/shared/ui";

import { type FieldIssue, useLeaveSetting } from "./field-issues";
import { VariableInput } from "./variable-input";

/*
 * Every node form is built from the controls below, so labels, spacing, help and problems look the same in all of
 * them. A form never styles its own label, input, select or button.
 */

type Labelled = {
  label: string;
  hint?: ReactNode;
  issue?: FieldIssue;
};

/**
 * One labelled control, with the setting's problem and help under it. `data-setting` tells the panel which setting
 * the admin leaves when focus moves out of the row.
 */
export function Row({ label, hint, issue, children }: Labelled & { children: ReactNode }) {
  return (
    <Field
      label={label}
      description={hint}
      invalid={Boolean(issue?.message)}
      data-setting={issue?.setting}
    >
      {children}
      <IssueText issue={issue} />
    </Field>
  );
}

/** A labelled set of controls: rows that can be added, nested settings, or a control that is not a form element. */
export function Group({ label, hint, issue, children }: Labelled & { children: ReactNode }) {
  const id = useId();
  return (
    <div
      role="group"
      aria-labelledby={id}
      className="flex flex-col gap-1.5"
      data-setting={issue?.setting}
    >
      <span id={id} className="text-sm font-medium">
        {label}
      </span>
      {children}
      <IssueText issue={issue} />
      {hint ? <Hint>{hint}</Hint> : null}
    </div>
  );
}

/** A bordered block for settings that belong to the choice above it. */
export function Nested({ children }: { children: ReactNode }) {
  return (
    <div className="flex flex-col gap-4 rounded-control border border-border p-3">{children}</div>
  );
}

export function Hint({ children }: { children: ReactNode }) {
  return <p className="text-xs text-muted">{children}</p>;
}

export function IssueText({ issue }: { issue?: FieldIssue }) {
  return issue?.message ? (
    <p role="alert" className="text-xs text-danger">
      {issue.message}
    </p>
  ) : null;
}

/** Text that may hold `{{node.field}}` variables. */
export function TextSetting({
  label,
  value,
  variables,
  onChange,
  multiline,
  issue,
  hint,
  inputKey,
}: Labelled & {
  value: unknown;
  variables: string[];
  onChange: (value: string) => void;
  multiline?: boolean;
  /** Changes when another node is shown, so the editor starts from that node's text. */
  inputKey: string;
}) {
  return (
    <Group label={label} hint={hint} issue={issue}>
      <VariableInput
        key={inputKey}
        label={label}
        value={typeof value === "string" ? value : ""}
        variables={variables}
        onChange={onChange}
        multiline={multiline}
        invalid={Boolean(issue?.message)}
      />
    </Group>
  );
}

/** Text without variables, such as a name or a time zone. */
export function PlainSetting({
  label,
  hint,
  issue,
  value,
  onChange,
  ...input
}: Labelled & {
  value: unknown;
  onChange: (value: string) => void;
} & Omit<ComponentProps<typeof Input>, "value" | "onChange">) {
  return (
    <Row label={label} hint={hint} issue={issue}>
      <Input
        {...input}
        value={typeof value === "string" ? value : String(value ?? "")}
        onChange={(event) => onChange(event.target.value)}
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
  hint,
}: Labelled & {
  value: unknown;
  options: SelectOption[];
  onChange: (value: string) => void;
  placeholder?: string;
}) {
  const { t } = useTranslation();
  const leave = useLeaveSetting();
  return (
    <div className="flex flex-col gap-1.5" data-setting={issue?.setting}>
      <SelectField
        label={label}
        description={hint}
        options={options}
        invalid={Boolean(issue?.message)}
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
  hint,
}: Labelled & {
  value: unknown;
  min?: number;
  max?: number;
  step?: number;
  onChange: (value: number) => void;
}) {
  return (
    <Row label={label} hint={hint} issue={issue}>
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
  hint,
}: {
  label: string;
  value: unknown;
  onChange: (value: boolean) => void;
  hint?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <CheckboxField label={label} checked={value === true} onCheckedChange={onChange} />
      {hint ? <Hint>{hint}</Hint> : null}
    </div>
  );
}

/** A value edited as JSON text. Text that does not parse stays in the box and is reported, never saved. */
export function JsonSetting({
  label,
  hint,
  issue,
  value,
  onChange,
  rows = 6,
  onInvalid,
}: Labelled & {
  value: unknown;
  onChange: (value: unknown) => void;
  rows?: number;
  /** Called when the text stops being JSON, for a form that must not keep the last good value. */
  onInvalid?: () => void;
}) {
  const { t } = useTranslation();
  const [draft, setDraft] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  return (
    <div data-setting={issue?.setting}>
      <TextareaField
        label={label}
        description={hint}
        error={invalid ? t("workflows.extras.invalid") : issue?.message}
        rows={rows}
        value={draft ?? JSON.stringify(value ?? null, null, 2)}
        onChange={(event) => {
          const raw = event.target.value;
          setDraft(raw);
          try {
            const parsed: unknown = JSON.parse(raw);
            setInvalid(false);
            onChange(parsed);
          } catch {
            setInvalid(true);
            onInvalid?.();
          }
        }}
        onBlur={() => {
          if (!invalid) setDraft(null);
        }}
      />
    </div>
  );
}

/** Rows that are added and removed, such as a Condition's rules or an End node's outputs. */
export function RowList<Item>({
  items,
  render,
  onChange,
  blank,
  keyOf,
  addLabel,
}: {
  items: Item[];
  render: (item: Item, change: (next: Item) => void, index: number) => ReactNode;
  onChange: (items: Item[]) => void;
  blank: Item | (() => Item);
  keyOf?: (item: Item, index: number) => string | number;
  addLabel?: string;
}) {
  const { t } = useTranslation();
  const makeBlank = () => (typeof blank === "function" ? (blank as () => Item)() : blank);
  return (
    <div className="flex flex-col gap-2">
      {items.map((item, index) => (
        // oxlint-disable-next-line react/no-array-index-key -- callers without stable IDs fall back to position
        <div
          key={keyOf ? keyOf(item, index) : index}
          className="flex items-start gap-1 rounded-control border border-border p-3 pr-1"
        >
          <div className="flex min-w-0 flex-1 flex-col gap-3">
            {render(
              item,
              (next) => onChange(items.map((old, i) => (i === index ? next : old))),
              index,
            )}
          </div>
          <Button
            variant="ghost"
            className="size-8 px-0"
            aria-label={t("common.remove")}
            onClick={() => onChange(items.filter((_, i) => i !== index))}
          >
            <Trash2 size={14} aria-hidden="true" />
          </Button>
        </div>
      ))}
      <Button variant="secondary" onClick={() => onChange([...items, makeBlank()])}>
        <Plus size={14} aria-hidden="true" />
        {addLabel ?? t("workflows.addRow")}
      </Button>
    </div>
  );
}
