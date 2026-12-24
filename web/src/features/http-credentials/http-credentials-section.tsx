"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type HttpCredentialKind,
  type HttpCredentialResponse,
  getHttpSignInOptions,
  startHttpSignInMutation,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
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

import { SIGN_IN_SERVICES, type SignInService } from "./sign-in-services";

type FieldSpec = { name: string; secret: boolean; optional?: boolean };
const NAMED = [
  { name: "name", secret: false },
  { name: "value", secret: true },
] as const;
/** The values each kind keeps; the API uses the same names. */
const FIELDS = {
  bearer: [{ name: "token", secret: true }],
  basic: [
    { name: "username", secret: false },
    { name: "password", secret: true, optional: true },
  ],
  header: NAMED,
  /** Its headers are its values; see `HeaderFields`. */
  headers: [],
  query: NAMED,
  oauth2_client: [
    { name: "token_url", secret: false },
    { name: "client_id", secret: false },
    { name: "client_secret", secret: true },
    { name: "scope", secret: false, optional: true },
  ],
  oauth2_user: [
    { name: "client_id", secret: false },
    { name: "client_secret", secret: true },
    { name: "scope", secret: false, optional: true },
    { name: "auth_url", secret: false },
    { name: "token_url", secret: false },
  ],
} as const satisfies Record<HttpCredentialKind, readonly FieldSpec[]>;
type FieldName = (typeof FIELDS)[HttpCredentialKind][number]["name"];
/** What the API accepts in one credential. */
const MAX_HEADERS = 10;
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
      {/* The address is only known in the browser. */}
      <Suspense fallback={null}>
        <SignInResult />
      </Suspense>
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
            {credential.signed_in === false ? `${t("httpCredentials.notSignedIn")} · ` : null}
            {credential.signed_in ? `${t("httpCredentials.signedIn")} · ` : null}
            {names ? t("httpCredentials.usedBy", { names }) : t("httpCredentials.unused")}
          </span>
        </span>
        <span className="flex flex-wrap gap-2">
          {credential.kind === "oauth2_user" ? <SignInButton credential={credential} /> : null}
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
  const [service, setService] = useState<SignInService>("google");
  const suggested = kind === "oauth2_user" && !credential ? SIGN_IN_SERVICES[service] : undefined;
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
      {kind === "oauth2_user" ? <CallbackAddress /> : null}
      {suggested ? (
        <SelectField
          label={t("httpCredentials.service")}
          value={service}
          onValueChange={(value) => setService(value as SignInService)}
          options={(["google", "x", "other"] as const).map((value) => ({
            value,
            label: t(`httpCredentials.services.${value}`),
          }))}
        />
      ) : null}
      {/* Another service starts from its own values. */}
      <ValueFields key={service} kind={kind} values={credential?.values ?? suggested} />
      <HostsField key={`${service}:hosts`} hosts={credential?.allowed_hosts ?? suggested?.hosts} />
    </FormDialog>
  );
}

/** What the admin registers at the service before signing in. */
function CallbackAddress() {
  const { t } = useTranslation();
  const signIn = useQuery(getHttpSignInOptions());
  if (!signIn.data) return null;
  return signIn.data.callback_url ? (
    <div className="flex flex-col gap-1 text-xs text-muted">
      <span>{t("httpCredentials.callbackHint")}</span>
      <code className="rounded-control bg-foreground/5 p-2 break-all">
        {signIn.data.callback_url}
      </code>
    </div>
  ) : (
    <p className="text-xs text-warning">{t("httpCredentials.callbackMissing")}</p>
  );
}

/** Opens the service; the browser comes back to this page. */
function SignInButton({ credential }: { credential: HttpCredentialResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const start = useMutation({
    ...startHttpSignInMutation(),
    onSuccess: ({ authorization_url }) => window.location.assign(authorization_url),
  });
  return (
    <>
      <Button
        variant={credential.signed_in ? "secondary" : "primary"}
        disabled={start.isPending}
        onClick={() => start.mutate({ path: { credential_id: credential.id } })}
      >
        {t(credential.signed_in ? "httpCredentials.signInAgain" : "httpCredentials.signIn")}
      </Button>
      <FormError>{start.error ? errorText(start.error) : null}</FormError>
    </>
  );
}

/** How the last sign-in ended, from the address the browser came back to. */
function SignInResult() {
  const { t } = useTranslation();
  const query = useSearchParams();
  const failure = query.get("http_sign_in_error");
  if (failure)
    return (
      <FormError>
        {t("httpCredentials.signInFailed")} {query.get("message")}
      </FormError>
    );
  return query.get("http_signed_in") ? (
    <p role="status" className="text-sm text-success">
      {t("httpCredentials.signInDone")}
    </p>
  ) : null;
}

function HostsField({ hosts }: { hosts: readonly string[] | undefined }) {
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
  values: Readonly<Record<string, unknown>> | undefined;
}) {
  const { t } = useTranslation();
  const given = (name: string) =>
    typeof values?.[name] === "string" ? (values[name] as string) : undefined;
  const label = (name: FieldName) =>
    name === "name"
      ? t(`httpCredentials.fields.${kind === "query" ? "queryName" : "headerName"}`)
      : t(`httpCredentials.fields.${name}`);
  return (
    <>
      {FIELDS[kind].map(({ name, secret, ...field }) => (
        <Field key={`${kind}:${name}`} label={label(name)}>
          <FieldControl
            name={name}
            type={secret ? "password" : "text"}
            required={!("optional" in field)}
            defaultValue={given(name)}
            autoComplete="off"
          />
        </Field>
      ))}
      {kind === "headers" ? (
        <HeaderFields values={values as Record<string, string> | undefined} />
      ) : null}
      {kind === "oauth2_client" || kind === "oauth2_user" ? (
        <SelectField
          name="client_auth"
          label={t("httpCredentials.fields.client_auth")}
          defaultValue={given("client_auth") ?? "header"}
          options={(["header", "body"] as const).map((value) => ({
            value,
            label: t(`httpCredentials.clientAuth.${value}`),
          }))}
        />
      ) : null}
      {kind === "query" ? (
        <p className="text-xs text-warning">{t("httpCredentials.queryWarning")}</p>
      ) : null}
    </>
  );
}

/** Header names with their secret values, added and removed row by row. */
function HeaderFields({ values }: { values: Record<string, string> | undefined }) {
  const { t } = useTranslation();
  const [rows, setRows] = useState(() =>
    Object.entries(values ?? { "": "" }).map(([name, value], id) => ({ id, name, value })),
  );
  const add = () =>
    setRows((old) => [
      ...old,
      { id: Math.max(-1, ...old.map((r) => r.id)) + 1, name: "", value: "" },
    ]);
  return (
    <>
      {rows.map((row) => (
        <div key={row.id} className="flex items-end gap-2">
          <Field label={t("httpCredentials.fields.headerName")} className="min-w-0 flex-1">
            <FieldControl name="header_name" required defaultValue={row.name} autoComplete="off" />
          </Field>
          <Field label={t("httpCredentials.fields.value")} className="min-w-0 flex-1">
            <FieldControl
              name="header_value"
              type="password"
              required
              defaultValue={row.value}
              autoComplete="off"
            />
          </Field>
          <Button
            variant="ghost"
            disabled={rows.length === 1}
            onClick={() => setRows((old) => old.filter((r) => r.id !== row.id))}
          >
            {t("common.remove")}
          </Button>
        </div>
      ))}
      <div>
        <Button variant="secondary" disabled={rows.length >= MAX_HEADERS} onClick={add}>
          {t("httpCredentials.addHeader")}
        </Button>
      </div>
    </>
  );
}

function readValues(form: FormData, kind: HttpCredentialKind): Record<string, string> {
  if (kind === "headers") {
    const values = form.getAll("header_value").map(String);
    return Object.fromEntries(
      form.getAll("header_name").map((name, i) => [String(name).trim(), values[i] ?? ""]),
    );
  }
  const read = Object.fromEntries(FIELDS[kind].map(({ name }) => [name, formText(form, name)]));
  return kind === "oauth2_client" || kind === "oauth2_user"
    ? { ...read, client_auth: formText(form, "client_auth") }
    : read;
}

function readCredential(form: FormData, kind: HttpCredentialKind) {
  return {
    name: formText(form, "title").trim(),
    allowed_hosts: formText(form, "hosts")
      .split(/[\s,]+/)
      .filter(Boolean),
    values: readValues(form, kind),
  };
}
