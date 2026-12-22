"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { apiErrorCode, type McpAppResponse, useApiErrorText } from "@/shared/api";
import { Field, FieldControl, FormDialog, FormError, formText, SelectField } from "@/shared/ui";

import { useAddMcpServer, useMcpApps, useMcpSignIn } from "./tool-queries";

/** Adds a well-known app as an MCP server, then opens its sign-in page or, for a token, its tools to review. */
export function AddMcpAppDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const list = useMcpApps();
  const add = useAddMcpServer();
  const signIn = useMcpSignIn();
  const [chosen, setChosen] = useState("");
  const app = list.data?.apps.find((a) => a.id === chosen) ?? list.data?.apps[0];
  if (!list.data || !app) return null;
  const blocked = app.auth === "oauth" && !list.data.callback_url;

  return (
    <FormDialog
      label={t("tools.mcp.addApp")}
      submitLabel={t(app.auth === "oauth" ? "tools.mcp.addAppSignIn" : "tools.mcp.addApp")}
      title={t("tools.mcp.addAppTitle")}
      description={t("tools.mcp.addAppDescription")}
      cancelLabel={t("common.cancel")}
      pending={add.isPending || signIn.isPending || blocked}
      error={add.isError ? errorText(add.error) : null}
      onOpen={add.reset}
      onSubmit={(form, close) =>
        add.mutate(
          { body: readApp(form, app) },
          {
            onSuccess: ({ id }) => {
              close();
              if (app.auth !== "oauth") return router.push(`/tools/mcp/${id}`);
              signIn.mutate(
                { path: { server_id: id } },
                {
                  // The server is saved; its card has the button to try again.
                  onError: (error) =>
                    router.push(
                      `/tools/mcp?sign_in_error=${apiErrorCode(error) ?? "oauth_failed"}`,
                    ),
                },
              );
            },
          },
        )
      }
    >
      <SelectField
        label={t("tools.mcp.app")}
        value={app.id}
        onValueChange={setChosen}
        options={list.data.apps.map(({ id, name }) => ({ value: id, label: name }))}
      />
      <p className="text-sm text-muted">
        {t(`tools.mcp.apps.${app.id}`)}{" "}
        <a
          href={app.docs_url}
          target="_blank"
          rel="noreferrer"
          className="text-primary hover:underline"
        >
          {t("tools.mcp.appDocs")}
        </a>
      </p>
      <AppFields key={app.id} app={app} callbackUrl={list.data.callback_url} />
      <FormError>{blocked ? t("errors.public_url_not_set") : null}</FormError>
    </FormDialog>
  );
}

function AppFields({ app, callbackUrl }: { app: McpAppResponse; callbackUrl: string | null }) {
  const { t } = useTranslation();
  return (
    <>
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={100} defaultValue={app.name} />
      </Field>
      {app.auth === "headers" ? (
        <Field label={t("tools.mcp.token")} description={t("tools.mcp.tokenHint")}>
          <FieldControl name="token" type="password" required autoComplete="off" />
        </Field>
      ) : null}
      {app.needs_client ? (
        <>
          {callbackUrl ? (
            <div className="flex flex-col gap-1 text-sm">
              <span className="font-medium">{t("tools.mcp.callbackUrl")}</span>
              <code className="text-xs break-all select-all">{callbackUrl}</code>
            </div>
          ) : null}
          <Field label={t("tools.mcp.clientId")}>
            <FieldControl name="client_id" required autoComplete="off" />
          </Field>
          <Field label={t("tools.mcp.clientSecret")}>
            <FieldControl name="client_secret" type="password" required autoComplete="off" />
          </Field>
        </>
      ) : null}
    </>
  );
}

function readApp(form: FormData, app: McpAppResponse) {
  const token = formText(form, "token").trim();
  return {
    name: formText(form, "name").trim(),
    url: app.url,
    auth: app.auth,
    scope: app.scope,
    headers: (token ? { Authorization: `Bearer ${token}` } : {}) as Record<string, string>,
    client_id: formText(form, "client_id").trim(),
    client_secret: formText(form, "client_secret").trim(),
  };
}
