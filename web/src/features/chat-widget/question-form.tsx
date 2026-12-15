"use client";

import { type FormEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Button,
  CheckboxField,
  DialogClose,
  DialogContent,
  DialogRoot,
  Field,
  FieldControl,
  Input,
  SelectField,
} from "@/shared/ui";

import type { AnswerContent, Send } from "./question-card";

/** One field of a question's form: MCP elicitation's subset, plus `format: "secret"`. */
export type FormField = {
  type: "string" | "number" | "integer" | "boolean" | "array";
  title?: string;
  description?: string;
  default?: unknown;
  format?: string;
  enum?: string[];
  oneOf?: { const: string; title?: string }[];
  items?: { enum?: string[]; anyOf?: { const: string; title?: string }[] };
  minimum?: number;
  maximum?: number;
};
export type FormSchema = { properties: Record<string, FormField>; required?: string[] };
type Values = Record<string, unknown>;

const INPUT_TYPE: Record<string, string> = {
  email: "email",
  uri: "url",
  date: "date",
  "date-time": "datetime-local",
};

function choicesOf(field: { enum?: string[]; oneOf?: { const: string; title?: string }[] }) {
  if (field.enum) return field.enum.map((value) => ({ value, label: value }));
  return (field.oneOf ?? []).map((choice) => ({
    value: choice.const,
    label: choice.title ?? choice.const,
  }));
}

function initialValues(schema: FormSchema): Values {
  return Object.fromEntries(
    Object.entries(schema.properties)
      .filter(([, field]) => field.default !== undefined && field.format !== "secret")
      .map(([name, field]) => [name, field.default]),
  );
}

/** What is sent: numbers as numbers, empty optional fields left out. */
function answerOf(schema: FormSchema, values: Values): AnswerContent {
  const sent: AnswerContent = {};
  for (const [name, field] of Object.entries(schema.properties)) {
    const value = values[name];
    if (value === undefined || value === "") continue;
    sent[name] = field.type === "number" || field.type === "integer" ? Number(value) : value;
  }
  return sent;
}

/**
 * A question's form. A secret field is typed in its own dialog, kept only in this component until the answer is
 * sent straight to the API, and never added to the chat.
 */
export function QuestionForm({
  schema,
  sending,
  send,
}: {
  schema: FormSchema;
  sending: boolean;
  send: Send;
}) {
  const { t } = useTranslation();
  const [values, setValues] = useState<Values>(() => initialValues(schema));
  const required = new Set(schema.required ?? []);
  const set = (name: string, value: unknown) =>
    setValues((current) => ({ ...current, [name]: value }));

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void send("accept", answerOf(schema, values));
  }

  return (
    <form className="flex flex-col gap-3" onSubmit={submit}>
      {Object.entries(schema.properties).map(([name, field]) => (
        <FormFieldInput
          key={name}
          name={name}
          field={field}
          required={required.has(name)}
          value={values[name]}
          onChange={(value) => set(name, value)}
          disabled={sending}
        />
      ))}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" className="h-8 px-3" disabled={sending}>
          {t("widget.ask.send")}
        </Button>
        <Button
          type="button"
          variant="ghost"
          className="h-8 px-3"
          disabled={sending}
          onClick={() => void send("decline")}
        >
          {t("widget.ask.decline")}
        </Button>
      </div>
    </form>
  );
}

type FieldInputProps = {
  name: string;
  field: FormField;
  required: boolean;
  value: unknown;
  onChange: (value: unknown) => void;
  disabled: boolean;
};

function FormFieldInput(props: FieldInputProps) {
  const { name, field, required, value, onChange, disabled } = props;
  const label = `${field.title ?? name}${required ? " *" : ""}`;
  if (field.format === "secret") return <SecretField {...props} label={label} />;
  if (field.type === "boolean") {
    return (
      <CheckboxField
        label={label}
        checked={value === true}
        onCheckedChange={(on) => onChange(on)}
        disabled={disabled}
      />
    );
  }
  if (field.type === "array") return <ManyChoices {...props} label={label} />;
  if (field.enum || field.oneOf) {
    return (
      <SelectField
        label={label}
        description={field.description}
        options={choicesOf(field)}
        value={typeof value === "string" ? value : undefined}
        onValueChange={onChange}
        required={required}
        disabled={disabled}
      />
    );
  }
  const numeric = field.type === "number" || field.type === "integer";
  return (
    <Field label={label} description={field.description}>
      <FieldControl
        type={numeric ? "number" : (INPUT_TYPE[field.format ?? ""] ?? "text")}
        step={field.type === "integer" ? 1 : "any"}
        min={field.minimum}
        max={field.maximum}
        value={value === undefined ? "" : String(value)}
        onChange={(event) => onChange(event.currentTarget.value)}
        required={required}
        disabled={disabled}
      />
    </Field>
  );
}

function ManyChoices({
  field,
  value,
  onChange,
  disabled,
  label,
}: FieldInputProps & { label: string }) {
  const chosen = Array.isArray(value) ? (value as string[]) : [];
  const choices = choicesOf({ enum: field.items?.enum, oneOf: field.items?.anyOf });
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="text-sm font-medium">{label}</legend>
      {choices.map((choice) => (
        <CheckboxField
          key={choice.value}
          label={choice.label}
          checked={chosen.includes(choice.value)}
          onCheckedChange={(on) =>
            onChange(on ? [...chosen, choice.value] : chosen.filter((v) => v !== choice.value))
          }
          disabled={disabled}
        />
      ))}
    </fieldset>
  );
}

/** A masked value typed in a dialog: the chat only shows that it was entered. */
function SecretField({
  field,
  value,
  onChange,
  disabled,
  label,
}: FieldInputProps & { label: string }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const entered = typeof value === "string" && value !== "";
  const title = field.title ?? label;
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-medium">{label}</span>
      <div className="flex items-center gap-2">
        <Button
          type="button"
          variant="secondary"
          className="h-8 px-3"
          disabled={disabled}
          onClick={() => setOpen(true)}
        >
          {entered ? t("widget.ask.changeSecret") : t("widget.ask.enterSecret", { field: title })}
        </Button>
        {entered ? (
          <span className="text-xs text-muted">{t("widget.ask.secretEntered")}</span>
        ) : null}
      </div>
      <SecretDialog
        title={title}
        open={open}
        onOpenChange={setOpen}
        onSave={(secret) => {
          onChange(secret);
          setOpen(false);
        }}
      />
    </div>
  );
}

/** Its own form: a React submit bubbles through the portal, so it must not reach the question's form. */
function SecretDialog({
  title,
  open,
  onOpenChange,
  onSave,
}: {
  title: string;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onSave: (secret: string) => void;
}) {
  const { t } = useTranslation();
  const inputId = useId();
  const [draft, setDraft] = useState("");

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    event.stopPropagation();
    onSave(draft);
    setDraft("");
  }

  return (
    <DialogRoot open={open} onOpenChange={onOpenChange}>
      <DialogContent title={title} description={t("widget.ask.secretHint")}>
        <form className="flex flex-col gap-3" onSubmit={save}>
          <label htmlFor={inputId} className="sr-only">
            {title}
          </label>
          <Input
            id={inputId}
            type="password"
            autoComplete="off"
            spellCheck={false}
            value={draft}
            onChange={(event) => setDraft(event.currentTarget.value)}
            required
          />
          <div className="flex justify-end gap-2">
            <DialogClose render={<Button type="button" variant="ghost" className="h-8 px-3" />}>
              {t("widget.ask.close")}
            </DialogClose>
            <Button type="submit" className="h-8 px-3">
              {t("widget.ask.save")}
            </Button>
          </div>
        </form>
      </DialogContent>
    </DialogRoot>
  );
}
