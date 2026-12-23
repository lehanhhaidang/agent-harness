"use client";

import type { MouseEvent } from "react";
import { useTranslation } from "react-i18next";

import {
  type ProviderErrorKind,
  type ProviderResponse,
  useApiErrorText,
  zProviderErrorKind,
} from "@/shared/api";
import { Button, Field, FieldControl, FormError, formText } from "@/shared/ui";

import { readCredentialValues } from "./credential-field";
import { useCheckConnection } from "./provider-queries";

const ERROR_KINDS: readonly ProviderErrorKind[] = zProviderErrorKind.options;

function isErrorKind(kind: string | null): kind is ProviderErrorKind {
  return ERROR_KINDS.some((known) => known === kind);
}

/** The translation key of a connection check's outcome. */
export function checkResultText(check: { ok: boolean; error_kind: string | null }) {
  if (check.ok) return "providers.check.ok" as const;
  return isErrorKind(check.error_kind)
    ? (`providers.check.${check.error_kind}` as const)
    : ("providers.check.failed" as const);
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
  const text = t(checkResultText(check.data));
  if (check.data.ok) {
    return (
      <p role="status" className="text-sm text-primary">
        {text}
      </p>
    );
  }
  return <FormError>{text}</FormError>;
}
