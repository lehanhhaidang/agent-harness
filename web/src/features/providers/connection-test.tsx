"use client";

import type { MouseEvent } from "react";
import { useTranslation } from "react-i18next";

import { type ProviderResponse, useApiErrorText } from "@/shared/api";
import { Button, Field, FieldControl, FormError, formText } from "@/shared/ui";

import { readCredentialValues } from "./credential-field";
import { useCheckConnection } from "./provider-queries";

/** Provider error kinds the backend reports (`ProviderErrorKind`). */
const ERROR_KINDS = [
  "auth",
  "rate_limit",
  "quota",
  "invalid_request",
  "unavailable",
  "blocked_address",
] as const;
type ErrorKind = (typeof ERROR_KINDS)[number];

function isErrorKind(kind: string | null): kind is ErrorKind {
  return ERROR_KINDS.some((known) => known === kind);
}

/**
 * Tests the values typed in the surrounding credentials form, before they are
 * saved, with one small request to the chosen model.
 */
export function ConnectionTest({ provider }: { provider: ProviderResponse }) {
  const { t } = useTranslation();
  const check = useCheckConnection();

  function test(event: MouseEvent<HTMLButtonElement>) {
    const form = event.currentTarget.form;
    if (!form?.reportValidity()) return;
    const data = new FormData(form);
    const values = readCredentialValues(data, provider.credential_schema);
    check.mutate({
      path: { provider: provider.name },
      body: { model: formText(data, "check_model"), values },
    });
  }

  return (
    <div className="flex flex-col gap-2">
      {/* Not required: the field sits inside the credentials form and must not block saving. */}
      <Field label={t("providers.checkModel")} description={t("providers.checkModelHint")}>
        <FieldControl
          name="check_model"
          placeholder={provider.model_placeholder ?? undefined}
          defaultValue={provider.model_placeholder ?? ""}
        />
      </Field>
      <div>
        <Button variant="secondary" disabled={check.isPending} onClick={test}>
          {t("providers.testConnection")}
        </Button>
      </div>
      <ConnectionResult check={check} />
    </div>
  );
}

/** Outcome of the last connection test, if any. */
export function ConnectionResult({ check }: { check: ReturnType<typeof useCheckConnection> }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();

  if (check.isError) return <FormError>{errorText(check.error)}</FormError>;
  if (!check.data) return null;
  if (check.data.ok) {
    return (
      <p role="status" className="text-sm text-primary">
        {t("providers.check.ok")}
      </p>
    );
  }
  const kind = check.data.error_kind;
  return (
    <FormError>
      {isErrorKind(kind) ? t(`providers.check.${kind}`) : t("providers.check.failed")}
    </FormError>
  );
}
