"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type ProviderResponse, useApiErrorText } from "@/shared/api";
import {
  Badge,
  Button,
  ConfirmButton,
  cx,
  FormError,
  ListCard,
  ListCardSkeleton,
  PageHeader,
  SkeletonLines,
} from "@/shared/ui";

import { ContextWindowForm } from "./context-window-form";
import { CredentialsForm } from "./credentials-form";
import { CustomProvidersSection } from "./custom-providers-section";
import {
  useCredentials,
  useCustomProviders,
  useDeleteCredentials,
  useProviders,
} from "./provider-queries";

export function ProvidersPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const providers = useProviders();
  const customProviders = useCustomProviders();
  const builtIn = providers.data?.filter((provider) => !provider.is_custom) ?? [];

  return (
    <>
      <PageHeader title={t("providers.title")} description={t("providers.description")} />
      <FormError>{providers.isError ? errorText(providers.error) : null}</FormError>
      <FormError>{customProviders.isError ? errorText(customProviders.error) : null}</FormError>
      {!providers.data && !providers.isError ? (
        <ListCardSkeleton rows={4} pill={false} label={t("common.loading")} />
      ) : null}
      {builtIn.length ? (
        <ListCard>
          {builtIn.map((provider) =>
            provider.is_managed ? (
              <ManagedProviderRow key={provider.name} provider={provider} />
            ) : (
              <ProviderRow key={provider.name} provider={provider} />
            ),
          )}
        </ListCard>
      ) : null}
      <CustomProvidersSection providers={customProviders.data ?? []} />
    </>
  );
}

/** Models whoever runs the server lends to this workspace: there is no key to enter and nothing to change. */
function ManagedProviderRow({ provider }: { provider: ProviderResponse }) {
  const { t } = useTranslation();
  const kinds = [
    { kind: "chat", models: provider.suggested_models ?? [] },
    { kind: "embedding", models: provider.embedding_models ?? [] },
    { kind: "rerank", models: provider.rerank_models ?? [] },
  ] as const;
  return (
    <div className="flex flex-col gap-2 px-4 py-3.5">
      <div className="flex items-center gap-2.5">
        <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-success" />
        <h2 className="text-sm font-medium">{provider.label}</h2>
        <Badge>{t("providers.managed.badge")}</Badge>
      </div>
      <p className="pl-4.5 text-xs text-muted">{t("providers.managed.description")}</p>
      <dl className="flex flex-col gap-1.5 pl-4.5 text-xs">
        {kinds
          .filter(({ models }) => models.length > 0)
          .map(({ kind, models }) => (
            <div key={kind} className="flex flex-wrap items-center gap-1.5">
              <dt className="text-muted">{t(`providers.managed.${kind}`)}</dt>
              {models.map((model) => (
                <dd key={model} className="rounded bg-foreground/6 px-1.5 py-0.5">
                  {model}
                </dd>
              ))}
            </div>
          ))}
      </dl>
    </div>
  );
}

function ProviderRow({ provider }: { provider: ProviderResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [editing, setEditing] = useState(false);
  const credentials = useCredentials(provider.name, editing && provider.configured);
  const ready = !provider.configured || credentials.isSuccess;

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-foreground/3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <div className="flex items-center gap-2.5">
            <span
              aria-hidden="true"
              className={cx(
                "size-2 shrink-0 rounded-full",
                provider.configured ? "bg-success" : "bg-muted/35",
              )}
            />
            <h2 className="text-sm font-medium">{provider.label}</h2>
          </div>
          {provider.description ? (
            <p className="pl-4.5 text-xs text-muted">{provider.description}</p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <span className="text-xs text-muted">
            {provider.configured ? t("providers.configured") : t("providers.notConfigured")}
          </span>
          <Button
            variant="secondary"
            className="h-8 px-3 text-xs"
            onClick={() => setEditing((open) => !open)}
          >
            {editing
              ? t("common.cancel")
              : provider.configured
                ? t("common.edit")
                : t("providers.configure")}
          </Button>
          {provider.configured ? (
            <DeleteCredentialsButton provider={provider} onDelete={() => setEditing(false)} />
          ) : null}
        </div>
      </div>

      {editing ? (
        <div className="border-t border-border bg-background/50 px-4 py-4">
          <div className="flex max-w-xl flex-col gap-4">
            <FormError>{credentials.isError ? errorText(credentials.error) : null}</FormError>
            {!ready && !credentials.isError ? (
              <SkeletonLines rows={2} label={t("common.loading")} />
            ) : null}
            {ready ? (
              <CredentialsForm
                provider={provider}
                stored={credentials.data?.values}
                onDone={() => setEditing(false)}
              />
            ) : null}
            {ready && provider.configured ? (
              <ContextWindowForm
                provider={provider.name}
                models={provider.suggested_models ?? []}
              />
            ) : null}
          </div>
        </div>
      ) : null}
    </div>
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
