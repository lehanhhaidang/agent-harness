"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type HttpCredentialKind,
  type HttpCredentialResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  ConfirmButton,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  Panel,
  SelectField,
  SkeletonLines,
  TextareaField,
} from "@/shared/ui";

import {
  useCreateHttpCredential,
  useDeleteHttpCredential,
  useHttpCredentials,
  useUpdateHttpCredential,
} from "./http-credential-queries";

const NAMED = [
  { name: "name", secret: false },
  { name: "value", secret: true },
] as const;
/** The values each kind keeps; the API uses the same names. */
const FIELDS = {
  bearer: [{ name: "token", secret: true }],
  basic: [
    { name: "username", secret: false },
    { name: "password", secret: true },
  ],
  header: NAMED,
  query: NAMED,
} as const satisfies Record<HttpCredentialKind, readonly { name: string; secret: boolean }[]>;
const KINDS = Object.keys(FIELDS) as HttpCredentialKind[];

/** Credentials saved once for the HTTP Request steps of workflows. */
export function HttpCredentialsSection() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const credentials = useHttpCredentials();
  return (
    <Panel
      title={t("httpCredentials.title")}
      description={t("httpCredentials.description")}
      actions={<CredentialDialog />}
    >
      <FormError>{credentials.error ? errorText(credentials.error) : null}</FormError>
      {credentials.isPending ? <SkeletonLines rows={2} label={t("common.loading")} /> : null}
      {credentials.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("httpCredentials.empty")}</p>
      ) : null}
      {credentials.data?.length ? (
        <ul className="flex flex-col divide-y divide-border text-sm">
          {credentials.data.map((credential) => (
            <CredentialRow key={credential.id} credential={credential} />
          ))}
        </ul>
      ) : null}
    </Panel>
  );
}

function CredentialRow({ credential }: { credential: HttpCredentialResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const remove = useDeleteHttpCredential();
  const names = credential.used_by.map((use) => use.name).join(", ");
  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="font-medium">{credential.name}</span>
          <span className="text-xs break-words text-muted">
            {t(`httpCredentials.kinds.${credential.kind}`)} · {credential.allowed_hosts.join(", ")}
          </span>
          <span className="text-xs text-muted">
            {names ? t("httpCredentials.usedBy", { names }) : t("httpCredentials.unused")}
          </span>
        </span>
        <span className="flex flex-wrap gap-2">
          <CredentialDialog credential={credential} />
          <ConfirmButton
            title={t("httpCredentials.deleteTitle", { name: credential.name })}
            description={t("httpCredentials.deleteHint")}
            confirmLabel={t("common.delete")}
            cancelLabel={t("common.cancel")}
            disabled={credential.used_by.length > 0 || remove.isPending}
            onConfirm={() => remove.mutate({ path: { credential_id: credential.id } })}
          >
            {t("common.delete")}
          </ConfirmButton>
        </span>
      </div>
      <FormError>{remove.error ? errorText(remove.error) : null}</FormError>
    </li>
  );
}

/** Add a credential, or edit `credential`, whose kind is fixed. */
function CredentialDialog({ credential }: { credential?: HttpCredentialResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateHttpCredential();
  const update = useUpdateHttpCredential();
  const mutation = credential ? update : create;
  const [chosen, setChosen] = useState<HttpCredentialKind>("bearer");
  const kind = credential?.kind ?? chosen;
  return (
    <FormDialog
      label={credential ? t("common.edit") : t("httpCredentials.add")}
      submitLabel={credential ? t("common.save") : t("httpCredentials.add")}
      variant={credential ? "secondary" : "primary"}
      title={credential ? t("httpCredentials.editTitle") : t("httpCredentials.addTitle")}
      description={t("httpCredentials.checkHint")}
      cancelLabel={t("common.cancel")}
      error={mutation.isError ? errorText(mutation.error) : null}
      pending={mutation.isPending}
      onOpen={mutation.reset}
      onSubmit={(form, close) => {
        const body = readCredential(form, kind);
        if (credential) {
          update.mutate({ path: { credential_id: credential.id }, body }, { onSuccess: close });
        } else {
          create.mutate({ body: { ...body, kind } }, { onSuccess: close });
        }
      }}
    >
      <Field label={t("fields.name")} description={t("httpCredentials.nameHint")}>
        <FieldControl name="title" required maxLength={100} defaultValue={credential?.name} />
      </Field>
      {credential ? null : (
        <SelectField
          name="kind"
          label={t("httpCredentials.kind")}
          value={kind}
          onValueChange={(value) => setChosen(value as HttpCredentialKind)}
          options={KINDS.map((value) => ({ value, label: t(`httpCredentials.kinds.${value}`) }))}
        />
      )}
      <ValueFields kind={kind} values={credential?.values} />
      <HostsField hosts={credential?.allowed_hosts} />
    </FormDialog>
  );
}

function HostsField({ hosts }: { hosts: string[] | undefined }) {
  const { t } = useTranslation();
  return (
    <TextareaField
      name="hosts"
      label={t("httpCredentials.hosts")}
      description={t("httpCredentials.hostsHint")}
      required
      spellCheck={false}
      placeholder="api.example.com"
      defaultValue={hosts?.join("\n")}
    />
  );
}

function ValueFields({
  kind,
  values,
}: {
  kind: HttpCredentialKind;
  values: Record<string, string> | undefined;
}) {
  const { t } = useTranslation();
  const label = (name: (typeof FIELDS)[HttpCredentialKind][number]["name"]) =>
    name === "name"
      ? t(`httpCredentials.fields.${kind === "query" ? "queryName" : "headerName"}`)
      : t(`httpCredentials.fields.${name}`);
  return (
    <>
      {FIELDS[kind].map(({ name, secret }) => (
        <Field key={`${kind}:${name}`} label={label(name)}>
          <FieldControl
            name={name}
            type={secret ? "password" : "text"}
            required={name !== "password"}
            defaultValue={values?.[name]}
            autoComplete="off"
          />
        </Field>
      ))}
      {kind === "query" ? (
        <p className="text-xs text-warning">{t("httpCredentials.queryWarning")}</p>
      ) : null}
    </>
  );
}

function readCredential(form: FormData, kind: HttpCredentialKind) {
  return {
    name: formText(form, "title").trim(),
    allowed_hosts: formText(form, "hosts")
      .split(/[\s,]+/)
      .filter(Boolean),
    values: Object.fromEntries(FIELDS[kind].map(({ name }) => [name, formText(form, name)])),
  };
}
