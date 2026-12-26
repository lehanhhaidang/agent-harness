"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  CredentialField,
  readCredentialValues,
  StoredSecrets,
  storedSecrets,
} from "@/features/providers";
import {
  type SystemCredentialResponse,
  type SystemProviderTypeResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  ConfirmButton,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  ListCard,
  ListCardSkeleton,
  PageHeader,
  SelectField,
} from "@/shared/ui";

import {
  useCreateSystemCredential,
  useDeleteSystemCredential,
  useSystemCredentials,
  useSystemProviderTypes,
  useUpdateSystemCredential,
} from "./system-queries";

/** Provider keys of the installation. Workspaces only ever get models that run on them. */
export function SystemProvidersPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const types = useSystemProviderTypes();
  const credentials = useSystemCredentials();
  const error = types.error ?? credentials.error;
  const loaded = types.data && credentials.data;

  return (
    <>
      <PageHeader
        title={t("system.providers.title")}
        description={t("system.providers.description")}
        actions={types.data ? <AddKeyDialog types={types.data} /> : null}
      />
      <FormError>{error ? errorText(error) : null}</FormError>
      {!loaded && !error ? (
        <ListCardSkeleton rows={2} pill={false} label={t("common.loading")} />
      ) : null}
      {loaded && credentials.data.length === 0 ? (
        <p className="text-sm text-muted">{t("system.providers.none")}</p>
      ) : null}
      {loaded && credentials.data.length > 0 ? (
        <ListCard>
          <ul className="divide-y divide-border">
            {credentials.data.map((credential) => (
              <KeyRow
                key={credential.id}
                credential={credential}
                type={types.data.find((item) => item.name === credential.provider)}
              />
            ))}
          </ul>
        </ListCard>
      ) : null}
    </>
  );
}

function AddKeyDialog({ types }: { types: SystemProviderTypeResponse[] }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateSystemCredential();
  const [provider, setProvider] = useState(types[0]?.name ?? "");
  const schema = types.find((item) => item.name === provider)?.credential_schema ?? [];

  return (
    <FormDialog
      label={t("system.providers.add")}
      title={t("system.providers.addTitle")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending}
      onOpen={create.reset}
      onSubmit={(form, close) =>
        create.mutate(
          {
            body: {
              provider,
              label: formText(form, "label"),
              values: readCredentialValues(form, schema),
            },
          },
          { onSuccess: close },
        )
      }
    >
      <SelectField
        name="provider"
        label={t("system.providers.provider")}
        value={provider}
        onValueChange={setProvider}
        options={types.map((item) => ({ value: item.name, label: item.label }))}
      />
      <NameField />
      {schema.map((field) => (
        <CredentialField key={`${provider}:${field.name}`} field={field} value={undefined} />
      ))}
    </FormDialog>
  );
}

function KeyRow({
  credential,
  type,
}: {
  credential: SystemCredentialResponse;
  type: SystemProviderTypeResponse | undefined;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateSystemCredential();
  const remove = useDeleteSystemCredential();
  const schema = type?.credential_schema ?? [];
  const path = { credential_id: credential.id };

  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
      <div className="flex min-w-0 flex-1 basis-56 flex-col gap-0.5">
        <span className="truncate font-medium">{credential.label}</span>
        <span className="text-xs text-muted">
          {type?.label ?? credential.provider} ·{" "}
          {t("system.providers.usedBy", { count: credential.models })}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <FormDialog
          label={t("common.edit")}
          submitLabel={t("common.save")}
          variant="secondary"
          title={credential.label}
          cancelLabel={t("common.cancel")}
          error={update.isError ? errorText(update.error) : null}
          pending={update.isPending}
          onOpen={update.reset}
          onSubmit={(form, close) =>
            update.mutate(
              {
                path,
                body: {
                  label: formText(form, "label"),
                  values: readCredentialValues(form, schema),
                },
              },
              { onSuccess: close },
            )
          }
        >
          <NameField value={credential.label} />
          <StoredSecrets {...storedSecrets(schema, credential.values)}>
            {schema.map((field) => (
              <CredentialField
                key={field.name}
                field={field}
                value={credential.values[field.name]}
              />
            ))}
          </StoredSecrets>
        </FormDialog>
        <ConfirmButton
          title={t("system.providers.deleteTitle", { name: credential.label })}
          description={t("system.providers.deleteDescription")}
          confirmLabel={t("common.delete")}
          cancelLabel={t("common.cancel")}
          disabled={remove.isPending}
          onConfirm={() => remove.mutate({ path })}
        >
          {t("common.delete")}
        </ConfirmButton>
      </div>
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
    </li>
  );
}

function NameField({ value }: { value?: string }) {
  const { t } = useTranslation();
  return (
    <Field label={t("system.providers.name")} description={t("system.providers.nameHint")}>
      <FieldControl name="label" required maxLength={120} defaultValue={value ?? ""} />
    </Field>
  );
}
