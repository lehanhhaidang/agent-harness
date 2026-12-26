"use client";

import { useTranslation } from "react-i18next";

import { StoredSecrets } from "@/features/providers";
import {
  type ExternalApiBody,
  type ExternalApiResponse,
  type IdentityMode,
  useApiErrorText,
} from "@/shared/api";
import {
  Breadcrumbs,
  ConfirmButton,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  PageHeader,
  Panel,
  SelectField,
  SkeletonLines,
} from "@/shared/ui";

import {
  useCreateExternalApi,
  useDeleteExternalApi,
  useExternalApis,
  useUpdateExternalApi,
} from "./knowledge-queries";

const IDENTITY_MODES: IdentityMode[] = ["id", "none", "full"];

function readConnection(form: FormData): ExternalApiBody {
  return {
    name: formText(form, "name").trim(),
    endpoint: formText(form, "endpoint").trim(),
    api_key: formText(form, "api_key").trim(),
    identity_mode: formText(form, "identity_mode") as IdentityMode,
    timeout_seconds: Number(formText(form, "timeout_seconds")),
  };
}

/** Connections to external knowledge services: endpoint, key (masked), and what they learn about askers. */
export function ExternalConnectionsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const apis = useExternalApis();
  const remove = useDeleteExternalApi();
  const listError = apis.error ?? remove.error;

  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref="/knowledge"
        backLabel={t("knowledge.backToList")}
        items={[
          { label: t("nav.knowledge"), href: "/knowledge" },
          { label: t("knowledge.external.title") },
        ]}
      />
      <PageHeader
        title={t("knowledge.external.title")}
        description={t("knowledge.external.description")}
        actions={<ConnectionDialog />}
      />
      <Panel title={t("knowledge.external.listTitle")}>
        <FormError>{listError ? errorText(listError) : null}</FormError>
        {!apis.data && !apis.isError ? (
          <SkeletonLines rows={3} label={t("common.loading")} />
        ) : null}
        {apis.data?.length === 0 ? (
          <p className="text-sm text-muted">{t("knowledge.external.empty")}</p>
        ) : null}
        {apis.data?.length ? (
          <ConnectionList
            apis={apis.data}
            onDelete={(apiId) => remove.mutate({ path: { api_id: apiId } })}
          />
        ) : null}
      </Panel>
    </>
  );
}

function ConnectionList({
  apis,
  onDelete,
}: {
  apis: ExternalApiResponse[];
  onDelete: (apiId: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <ul className="flex flex-col divide-y divide-border text-sm">
      {apis.map((api) => (
        <li key={api.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
          <span className="flex flex-col">
            <span className="font-medium">{api.name}</span>
            <span className="font-mono text-xs text-muted">{api.endpoint}</span>
            <span className="text-xs text-muted">
              {t(`knowledge.external.identity.${api.identity_mode}`)} ·{" "}
              {t("knowledge.external.usedBy", { count: api.knowledge_base_count })}
            </span>
          </span>
          <span className="flex gap-2">
            <ConnectionDialog api={api} />
            <ConfirmButton
              title={t("knowledge.external.deleteTitle", { name: api.name })}
              description={t("knowledge.external.deleteHint")}
              confirmLabel={t("common.delete")}
              cancelLabel={t("common.cancel")}
              disabled={api.knowledge_base_count > 0}
              onConfirm={() => onDelete(api.id)}
            >
              {t("common.delete")}
            </ConfirmButton>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** Add a connection, or edit `api`. The endpoint is probed before anything is saved. */
function ConnectionDialog({ api }: { api?: ExternalApiResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateExternalApi();
  const update = useUpdateExternalApi();
  const mutation = api ? update : create;

  return (
    <FormDialog
      label={api ? t("common.edit") : t("knowledge.external.add")}
      submitLabel={api ? t("common.save") : undefined}
      variant={api ? "secondary" : "primary"}
      title={api ? t("knowledge.external.editTitle") : t("knowledge.external.addTitle")}
      description={t("knowledge.external.probeHint")}
      cancelLabel={t("common.cancel")}
      error={mutation.isError ? errorText(mutation.error) : null}
      pending={mutation.isPending}
      onOpen={mutation.reset}
      onSubmit={(form, close) => {
        const body = readConnection(form);
        if (api) update.mutate({ path: { api_id: api.id }, body }, { onSuccess: close });
        else create.mutate({ body }, { onSuccess: close });
      }}
    >
      <ConnectionFields api={api} />
    </FormDialog>
  );
}

function ConnectionFields({ api }: { api?: ExternalApiResponse }) {
  const { t } = useTranslation();
  return (
    <StoredSecrets addresses={{ endpoint: api?.endpoint }} secrets={{ api_key: api?.api_key }}>
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={255} defaultValue={api?.name} />
      </Field>
      <Field
        label={t("knowledge.external.endpoint")}
        description={t("knowledge.external.endpointHint")}
      >
        <FieldControl
          name="endpoint"
          type="url"
          required
          maxLength={2048}
          defaultValue={api?.endpoint}
          placeholder="https://kb.example.com/api"
        />
      </Field>
      <Field
        label={t("knowledge.external.apiKey")}
        description={api ? t("knowledge.external.apiKeyKeep") : undefined}
      >
        <FieldControl
          name="api_key"
          required
          maxLength={4096}
          defaultValue={api?.api_key}
          autoComplete="off"
        />
      </Field>
      <SelectField
        name="identity_mode"
        label={t("knowledge.external.identityMode")}
        description={t("knowledge.external.identityHint")}
        defaultValue={api?.identity_mode ?? "id"}
        options={IDENTITY_MODES.map((mode) => ({
          value: mode,
          label: t(`knowledge.external.identity.${mode}`),
        }))}
      />
      <Field label={t("knowledge.external.timeout")}>
        <FieldControl
          name="timeout_seconds"
          type="number"
          required
          min={1}
          max={60}
          defaultValue={api?.timeout_seconds ?? 10}
        />
      </Field>
    </StoredSecrets>
  );
}
