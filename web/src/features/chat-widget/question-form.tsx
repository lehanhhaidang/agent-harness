"use client";

import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  answerOf,
  FormFieldInput,
  type FormSchema,
  initialValues,
  type Values,
} from "@/shared/schema-form";
import { Button } from "@/shared/ui";

import type { Send } from "./question-card";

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
