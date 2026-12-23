"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { type UploadLimitsResponse, useApiErrorText } from "@/shared/api";
import {
  Button,
  CheckboxField,
  Field,
  FieldControl,
  FormError,
  formText,
  PageHeader,
  Panel,
  PanelSkeleton,
  useToast,
} from "@/shared/ui";

import { useSetUploadLimits, useUploadLimits } from "./settings-queries";

/** How large a document may be and which types the workspace accepts. */
export function UploadsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const limits = useUploadLimits();

  return (
    <>
      <PageHeader
        title={t("settings.nav.uploads")}
        description={t("settings.uploads.description")}
      />
      <FormError>{limits.isError ? errorText(limits.error) : null}</FormError>
      {!limits.data && !limits.isError ? <PanelSkeleton label={t("common.loading")} /> : null}
      {limits.data ? <UploadsForm limits={limits.data} /> : null}
    </>
  );
}

function UploadsForm({ limits }: { limits: UploadLimitsResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSetUploadLimits();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    save.mutate(
      {
        body: {
          max_file_mb: Number(formText(form, "max_file_mb")),
          allowed_extensions: limits.supported_extensions.filter((type) => form.has(type)),
        },
      },
      { onSuccess: () => toast.add({ title: t("common.saved") }) },
    );
  }

  return (
    <Panel>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field
          label={t("settings.uploads.maxFile")}
          description={t("tools.upTo", { value: limits.ceiling_mb })}
        >
          <FieldControl
            name="max_file_mb"
            type="number"
            min={1}
            max={limits.ceiling_mb}
            required
            defaultValue={limits.max_file_mb}
          />
        </Field>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-2 text-sm font-medium">{t("settings.uploads.types")}</legend>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {limits.supported_extensions.map((type) => (
              <CheckboxField
                key={type}
                name={type}
                label={type.toUpperCase()}
                defaultChecked={limits.allowed_extensions.includes(type)}
              />
            ))}
          </div>
        </fieldset>
        <FormError>{save.isError ? errorText(save.error) : null}</FormError>
        <div className="flex justify-end">
          <Button type="submit" disabled={save.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
