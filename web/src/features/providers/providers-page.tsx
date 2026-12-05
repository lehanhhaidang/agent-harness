"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type ProviderResponse, useApiErrorText } from "@/shared/api";
import {
  Button,
  ConfirmButton,
  FormError,
  PageHeader,
  Panel,
  PanelSkeleton,
  SkeletonLines,
} from "@/shared/ui";

import { CredentialsForm } from "./credentials-form";
import { useCredentials, useDeleteCredentials, useProviders } from "./provider-queries";

export function ProvidersPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const providers = useProviders();

  return (
    <>
      <PageHeader title={t("providers.title")} description={t("providers.description")} />
      <FormError>{providers.isError ? errorText(providers.error) : null}</FormError>
      {!providers.data && !providers.isError ? (
        <div role="status" aria-label={t("common.loading")} className="flex flex-col gap-6">
          <PanelSkeleton lines={2} />
          <PanelSkeleton lines={2} />
          <PanelSkeleton lines={2} />
        </div>
      ) : null}
      {providers.data?.map((provider) => (
        <ProviderPanel key={provider.name} provider={provider} />
      ))}
    </>
  );
}

function ProviderPanel({ provider }: { provider: ProviderResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [editing, setEditing] = useState(false);
  const credentials = useCredentials(provider.name, editing && provider.configured);
  const ready = !provider.configured || credentials.isSuccess;

  return (
    <Panel
      title={provider.label}
      description={provider.description}
      actions={
        <>
          <span className="text-sm text-muted">
            {provider.configured ? t("providers.configured") : t("providers.notConfigured")}
          </span>
          <Button variant="secondary" disabled={editing} onClick={() => setEditing(true)}>
            {provider.configured ? t("common.edit") : t("providers.configure")}
          </Button>
          {provider.configured ? (
            <DeleteCredentialsButton provider={provider} onDelete={() => setEditing(false)} />
          ) : null}
        </>
      }
    >
      <FormError>{credentials.isError ? errorText(credentials.error) : null}</FormError>
      {editing && !ready && !credentials.isError ? (
        <SkeletonLines rows={2} label={t("common.loading")} />
      ) : null}
      {editing && ready ? (
        <CredentialsForm
          provider={provider}
          stored={credentials.data?.values}
          onDone={() => setEditing(false)}
        />
      ) : null}
    </Panel>
  );
}

function DeleteCredentialsButton({
  provider,
  onDelete,
}: {
  provider: ProviderResponse;
  onDelete: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const remove = useDeleteCredentials();
  return (
    <>
      <ConfirmButton
        title={t("providers.deleteTitle", { provider: provider.label })}
        description={t("providers.deleteDescription")}
        confirmLabel={t("common.delete")}
        cancelLabel={t("common.cancel")}
        disabled={remove.isPending}
        onConfirm={() => {
          onDelete();
          remove.mutate({ path: { provider: provider.name } });
        }}
      >
        {t("common.delete")}
      </ConfirmButton>
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
    </>
  );
}
