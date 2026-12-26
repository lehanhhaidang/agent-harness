"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type CustomProviderResponse, useApiErrorText } from "@/shared/api";
import {
  Button,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  ListCard,
  TextareaField,
  TypeToConfirmButton,
} from "@/shared/ui";

import { ContextWindowForm } from "./context-window-form";
import {
  useCheckCustomProvider,
  useCreateCustomProvider,
  useDeleteCustomProvider,
  useUpdateCustomProvider,
} from "./provider-queries";
import { StoredSecrets } from "./stored-secrets";

function parseModels(raw: string): string[] {
  return raw
    .split(/[\n,]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

/** Manage workspace-owned custom OpenAI-compatible model providers (`custom:<slug>`). */
export function CustomProvidersSection({
  providers,
}: {
  providers: readonly CustomProviderResponse[];
}) {
  const { t } = useTranslation();

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="flex flex-col gap-0.5">
          <h2 className="text-base font-semibold">{t("providers.custom.title")}</h2>
          <p className="text-sm text-muted">{t("providers.custom.description")}</p>
        </div>
        <AddCustomProviderDialog />
      </div>
      {providers.length === 0 ? (
        <p className="rounded-panel border border-border bg-surface px-4 py-6 text-center text-sm text-muted">
          {t("providers.custom.empty")}
        </p>
      ) : (
        <ListCard>
          {providers.map((item) => (
            <CustomProviderRow key={item.id} provider={item} />
          ))}
        </ListCard>
      )}
    </section>
  );
}

function AddCustomProviderDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateCustomProvider();

  return (
    <FormDialog
      label={t("providers.custom.add")}
      title={t("providers.custom.addTitle")}
      description={t("providers.custom.addDescription")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending}
      onOpen={create.reset}
      onSubmit={(form, close) => {
        const apiKey = formText(form, "api_key").trim();
        create.mutate(
          {
            body: {
              label: formText(form, "label").trim(),
              base_url: formText(form, "base_url").trim(),
              api_key: apiKey || null,
              models: parseModels(formText(form, "models")),
            },
          },
          { onSuccess: close },
        );
      }}
    >
      <CustomProviderFields />
    </FormDialog>
  );
}

function CustomProviderRow({ provider }: { provider: CustomProviderResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [editing, setEditing] = useState(false);
  const remove = useDeleteCustomProvider();

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-foreground/3">
        <div className="flex min-w-0 flex-col gap-0.5">
          <div className="flex items-center gap-2.5">
            <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-success" />
            <h3 className="truncate text-sm font-medium">{provider.label}</h3>
            <code className="rounded bg-foreground/6 px-1.5 py-0.5 text-[11px] text-muted">
              {provider.provider}
            </code>
          </div>
          <p className="truncate pl-4.5 text-xs text-muted">{provider.base_url}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="secondary"
            className="h-8 px-3 text-xs"
            onClick={() => setEditing((open) => !open)}
          >
            {editing ? t("common.cancel") : t("common.edit")}
          </Button>
          <TypeToConfirmButton
            label={t("common.delete")}
            title={t("providers.custom.deleteTitle", { provider: provider.label })}
            description={t("providers.custom.deleteDescription")}
            expectedText={provider.label}
            promptLabel={t("common.confirmType", { name: provider.label })}
            confirmLabel={t("common.delete")}
            cancelLabel={t("common.cancel")}
            disabled={remove.isPending}
            onConfirm={() => remove.mutate({ path: { provider_id: provider.id } })}
          />
        </div>
      </div>
      {editing ? (
        <EditCustomProviderForm provider={provider} onDone={() => setEditing(false)} />
      ) : null}
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
    </div>
  );
}

function EditCustomProviderForm({
  provider,
  onDone,
}: {
  provider: CustomProviderResponse;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateCustomProvider();
  const check = useCheckCustomProvider();
  const [testModel, setTestModel] = useState(provider.models[0] ?? "");

  return (
    <div className="flex flex-col gap-4 border-t border-border bg-background/50 px-4 py-4">
      <form
        className="flex max-w-xl flex-col gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          const form = new FormData(event.currentTarget);
          update.mutate(
            {
              path: { provider_id: provider.id },
              body: {
                label: formText(form, "label").trim(),
                base_url: formText(form, "base_url").trim(),
                api_key: formText(form, "api_key").trim(),
                models: parseModels(formText(form, "models")),
              },
            },
            { onSuccess: onDone },
          );
        }}
      >
        <CustomProviderFields provider={provider} />
        <div className="flex flex-wrap items-end gap-2">
          <Field label={t("providers.checkModel")} className="min-w-[12rem] flex-1">
            <FieldControl
              name="check_model"
              value={testModel}
              onChange={(event) => setTestModel(event.target.value)}
              placeholder={provider.models[0] ?? "model-id"}
            />
          </Field>
          <Button
            type="button"
            variant="secondary"
            disabled={check.isPending || !testModel.trim()}
            onClick={() =>
              check.mutate({
                path: { provider_id: provider.id },
                body: { model: testModel.trim() },
              })
            }
          >
            {t("providers.testConnection")}
          </Button>
        </div>
        {check.data ? (
          <p className={check.data.ok ? "text-xs text-success" : "text-xs text-danger"}>
            {check.data.ok
              ? t("providers.check.ok")
              : (check.data.message ?? check.data.error_kind)}
          </p>
        ) : null}
        <FormError>{update.isError ? errorText(update.error) : null}</FormError>
        <FormError>{check.isError ? errorText(check.error) : null}</FormError>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onDone}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" disabled={update.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
      <ContextWindowForm provider={provider.provider} models={provider.models} />
    </div>
  );
}

function CustomProviderFields({ provider }: { provider?: CustomProviderResponse }) {
  const { t } = useTranslation();
  return (
    <StoredSecrets
      addresses={{ base_url: provider?.base_url }}
      secrets={{ api_key: provider?.masked_api_key }}
    >
      <Field label={t("fields.name")}>
        <FieldControl
          name="label"
          required
          maxLength={120}
          defaultValue={provider?.label ?? ""}
          placeholder={t("providers.custom.namePlaceholder")}
        />
      </Field>
      <Field label={t("providers.custom.baseUrl")} description={t("providers.custom.baseUrlHint")}>
        <FieldControl
          name="base_url"
          required
          maxLength={2048}
          defaultValue={provider?.base_url ?? ""}
          placeholder="https://api.deepseek.com/v1"
        />
      </Field>
      <Field label={t("providers.custom.apiKey")} description={t("providers.custom.apiKeyHint")}>
        <FieldControl
          name="api_key"
          type="password"
          maxLength={512}
          defaultValue={provider?.masked_api_key ?? ""}
          placeholder="sk-..."
        />
      </Field>
      <TextareaField
        name="models"
        label={t("providers.custom.models")}
        description={t("providers.custom.modelsHint")}
        defaultValue={provider?.models.join("\n") ?? ""}
        placeholder={"deepseek-chat\ndeepseek-reasoner"}
      />
    </StoredSecrets>
  );
}
