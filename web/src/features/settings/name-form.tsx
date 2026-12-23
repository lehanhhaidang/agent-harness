"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Button, Field, FieldControl, FormError, formText } from "@/shared/ui";

/** One name with its Save button. */
export function NameForm({
  label,
  name,
  error,
  saving,
  onSave,
}: {
  label: string;
  name: string;
  error: unknown;
  saving: boolean;
  onSave: (name: string) => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSave(formText(new FormData(event.currentTarget), "name"));
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <Field label={label}>
        <FieldControl name="name" required maxLength={255} defaultValue={name} />
      </Field>
      <FormError>{error ? errorText(error) : null}</FormError>
      <div className="flex justify-end">
        <Button type="submit" disabled={saving}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}
