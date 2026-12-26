"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { type ProviderResponse, useApiErrorText } from "@/shared/api";
import { Button, FormError, useToast } from "@/shared/ui";

import { ConnectionTest } from "./connection-test";
import { CredentialField, readCredentialValues } from "./credential-field";
import { useSaveCredentials } from "./provider-queries";
import { StoredSecrets, storedSecrets } from "./stored-secrets";

/**
 * Edits a provider's credentials. Secrets arrive masked; sending a mask back
 * keeps the stored secret, so the admin only retypes what changes.
 */
export function CredentialsForm({
  provider,
  stored,
  onDone,
}: {
  provider: ProviderResponse;
  stored: Record<string, string> | undefined;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSaveCredentials();
  const path = { provider: provider.name };

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = readCredentialValues(
      new FormData(event.currentTarget),
      provider.credential_schema,
    );
    save.mutate(
      { path, body: { values } },
      {
        onSuccess: () => {
          toast.add({ title: t("providers.saved", { provider: provider.label }) });
          onDone();
        },
      },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <StoredSecrets {...storedSecrets(provider.credential_schema, stored)}>
        {provider.credential_schema.map((field) => (
          <CredentialField key={field.name} field={field} value={stored?.[field.name]} />
        ))}
      </StoredSecrets>
      <ConnectionTest provider={provider} />
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" onClick={onDone}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" disabled={save.isPending}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}
