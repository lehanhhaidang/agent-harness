"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type McpAuthKind, type McpServerResponse, useApiErrorText } from "@/shared/api";
import { Field, FieldControl, FormDialog, formText, SelectField, TextareaField } from "@/shared/ui";

import { headerLines, parseHeaders } from "./header-lines";
import { useAddMcpServer, useEditMcpServer } from "./tool-queries";

/** Adds a server, then opens its page, where its tools wait for review. */
export function AddMcpServerDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const add = useAddMcpServer();
  const [auth, setAuth] = useState<McpAuthKind>("none");
  const [badHeaders, setBadHeaders] = useState(false);

  return (
    <FormDialog
      label={t("tools.mcp.add")}
      variant="secondary"
      title={t("tools.mcp.addTitle")}
      description={t("tools.mcp.addDescription")}
      cancelLabel={t("common.cancel")}
      pending={add.isPending}
      error={errorOf(add, badHeaders, t("tools.headersInvalid"), errorText)}
      onOpen={() => {
        add.reset();
        setBadHeaders(false);
      }}
      onSubmit={(form, close) => {
        const headers = auth === "headers" ? parseHeaders(formText(form, "headers")) : {};
        setBadHeaders(headers === null);
        if (headers === null) return;
        add.mutate(
          {
            body: {
              name: formText(form, "name").trim(),
              url: formText(form, "url").trim(),
              auth,
              headers,
              client_id: formText(form, "client_id").trim(),
              client_secret: formText(form, "client_secret"),
              scope: formText(form, "scope"),
            },
          },
          {
            onSuccess: (server) => {
              close();
              router.push(`/tools/mcp/${server.id}`);
            },
          },
        );
      }}
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={100} />
      </Field>
      <Field label={t("tools.mcp.url")} description={t("tools.mcp.urlHint")}>
        <FieldControl name="url" type="url" required placeholder="https://mcp.example.com/mcp" />
      </Field>
      <SelectField
        label={t("tools.mcp.auth")}
        value={auth}
        onValueChange={(value) => setAuth(value as McpAuthKind)}
        options={(["none", "headers", "oauth"] as const).map((value) => ({
          value,
          label: t(`tools.mcp.authKinds.${value}`),
        }))}
      />
      {auth === "headers" ? <HeadersField /> : null}
      {auth === "oauth" ? <OAuthClientFields /> : null}
    </FormDialog>
  );
}

function errorOf(
  mutation: { isError: boolean; error: unknown },
  badHeaders: boolean,
  headersText: string,
  errorText: (error: unknown) => string,
): string | null {
  if (badHeaders) return headersText;
  return mutation.isError ? errorText(mutation.error) : null;
}

export function HeadersField({ headers }: { headers?: Record<string, string> }) {
  const { t } = useTranslation();
  return (
    <TextareaField
      name="headers"
      rows={3}
      label={t("tools.headers")}
      description={t("tools.headersHint")}
      defaultValue={headerLines(headers)}
      placeholder="Authorization: Bearer …"
    />
  );
}

function OAuthClientFields({ clientId = "", scope = "" }: { clientId?: string; scope?: string }) {
  const { t } = useTranslation();
  return (
    <>
      <Field label={t("tools.mcp.clientId")} description={t("tools.mcp.clientIdHint")}>
        <FieldControl name="client_id" defaultValue={clientId} autoComplete="off" />
      </Field>
      <Field label={t("tools.mcp.clientSecret")}>
        <FieldControl name="client_secret" type="password" autoComplete="off" />
      </Field>
      <Field label={t("tools.mcp.scope")} description={t("tools.mcp.scopeHint")}>
        <FieldControl name="scope" defaultValue={scope} maxLength={4000} autoComplete="off" />
      </Field>
    </>
  );
}

/** A new address may be another server, so changing it drops approvals and stored secrets. */
export function EditMcpServerDialog({ server }: { server: McpServerResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const edit = useEditMcpServer();
  const [badHeaders, setBadHeaders] = useState(false);
  return (
    <FormDialog
      label={t("common.edit")}
      submitLabel={t("common.save")}
      variant="secondary"
      title={t("tools.mcp.editTitle", { name: server.name })}
      description={t("tools.mcp.editDescription")}
      cancelLabel={t("common.cancel")}
      pending={edit.isPending}
      error={errorOf(edit, badHeaders, t("tools.headersInvalid"), errorText)}
      onOpen={() => {
        edit.reset();
        setBadHeaders(false);
      }}
      onSubmit={(form, close) => {
        const headers = server.auth === "headers" ? parseHeaders(formText(form, "headers")) : {};
        setBadHeaders(headers === null);
        if (headers === null) return;
        const url = formText(form, "url").trim();
        const secret = formText(form, "client_secret");
        const oauth = server.auth === "oauth";
        edit.mutate(
          {
            path: { server_id: server.id },
            body: {
              name: formText(form, "name").trim(),
              timeout_seconds: Number(formText(form, "timeout")),
              ...(url === server.url ? {} : { url }),
              ...(server.auth === "headers" ? { headers } : {}),
              ...(oauth
                ? { client_id: formText(form, "client_id").trim(), scope: formText(form, "scope") }
                : {}),
              ...(oauth && secret ? { client_secret: secret } : {}),
            },
          },
          { onSuccess: close },
        );
      }}
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={100} defaultValue={server.name} />
      </Field>
      <Field label={t("tools.mcp.url")}>
        <FieldControl name="url" type="url" required defaultValue={server.url} />
      </Field>
      <Field label={t("tools.timeout")}>
        <FieldControl
          name="timeout"
          type="number"
          min={1}
          required
          defaultValue={server.timeout_seconds}
        />
      </Field>
      {server.auth === "headers" ? <HeadersField headers={server.headers} /> : null}
      {server.auth === "oauth" ? (
        <OAuthClientFields clientId={server.client_id} scope={server.scope} />
      ) : null}
    </FormDialog>
  );
}
