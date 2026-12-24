"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useHttpCredentials } from "@/features/http-credentials";
import { ROUTES } from "@/shared/routes";
import { Disclosure } from "@/shared/ui";

import { ImportCurl } from "./import-curl";
import {
  ChoiceSetting,
  FlagSetting,
  JsonSetting,
  NumberSetting,
  PlainSetting,
  TextSetting,
} from "./node-fields";
import type { SettingsProps } from "./node-settings";
import { PairsSetting } from "./pairs-setting";
import { PathSetting } from "./path-fields";

const METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"];
/** The headers offered first; credentials never travel in a workflow's settings. */
const HEADERS = ["Accept", "Accept-Language", "Content-Type", "User-Agent"];

/** An HTTP request: the parts everyone needs first, paging and GraphQL behind Options. */
export function HttpSettings({ node, settings: s, variables, issueOf, onChange }: SettingsProps) {
  const { t } = useTranslation();
  const set = (change: Record<string, unknown>) => onChange({ ...s, ...change });
  const field = (key: string) => ({
    value: s[key],
    issue: issueOf(key),
    onChange: (value: unknown) => set({ [key]: value }),
  });
  const pairs = (key: "query" | "headers") => ({
    ...field(key),
    key: `${node.key}:${key}:${imports}`,
    inputKey: `${node.key}:${key}:${imports}`,
    label: t(`workflows.http.${key}`),
    nameLabel: t("workflows.http.name"),
    valueLabel: t("workflows.http.value"),
    variables,
  });
  const get = s.method === "GET";
  // The editors below keep their own text; a new number makes them start from the imported one.
  const [imports, setImports] = useState(0);
  return (
    <>
      <ImportCurl
        key={`${node.key}:curl`}
        onImport={({ settings, secrets }) => {
          setImports(imports + 1);
          set({
            ...settings,
            graphql: false,
            next_path: [],
            cursor_param: "",
            // Left empty, it blocks publishing until someone chooses a credential.
            credential_id: secrets.length ? s.credential_id || "" : s.credential_id,
          });
        }}
      />
      <ChoiceSetting
        {...field("method")}
        label={t("workflows.resources.method")}
        options={METHODS.map((value) => ({ value, label: value }))}
        onChange={(method) =>
          set({
            method,
            // The API refuses GraphQL without POST and paging without GET; a GET carries no body.
            ...(method === "GET" ? { body: null } : { next_path: [], cursor_param: "" }),
            ...(method === "POST" ? {} : { graphql: false, partial_data: false }),
          })
        }
      />
      <TextSetting
        {...field("url")}
        inputKey={`${node.key}url${imports}`}
        label={t("workflows.resources.url")}
        variables={variables}
      />
      <CredentialSetting
        value={s.credential_id}
        issue={issueOf("credential_id")}
        onChange={(credential_id) => set({ credential_id })}
      />
      <PairsSetting {...pairs("query")} />
      <PairsSetting {...pairs("headers")} names={HEADERS} hint={t("workflows.http.headersHint")} />
      {get ? null : (
        <JsonSetting
          key={`${node.key}:body:${imports}`}
          {...field("body")}
          value={s.body ?? {}}
          label={t("workflows.http.body")}
          hint={t(`workflows.http.${(node.version ?? 1) > 1 ? "typedBodyHint" : "bodyHint"}`)}
        />
      )}
      <ChoiceSetting
        {...field("response")}
        label={t("workflows.resources.response")}
        options={[
          { value: "json", label: "JSON" },
          { value: "text", label: t("workflows.resources.text") },
          { value: "file", label: t("workflows.resources.binary") },
        ]}
      />
      {s.response === "file" ? (
        <TextSetting
          {...field("filename")}
          inputKey={`${node.key}filename`}
          label={t("workflows.resources.filename")}
          variables={variables}
        />
      ) : null}
      <Disclosure variant="inline" title={t("workflows.http.options")}>
        <div className="flex flex-col gap-4">
          {get ? (
            <>
              <PathSetting
                label={t("workflows.http.nextPath")}
                hint={t("workflows.http.nextPathHint")}
                issue={issueOf("next_path")}
                path={s.next_path}
                onChange={(next_path) => set({ next_path })}
              />
              <PlainSetting
                {...field("cursor_param")}
                label={t("workflows.http.cursorParam")}
                hint={t("workflows.http.cursorParamHint")}
              />
              <NumberSetting {...field("pages")} min={1} label={t("workflows.resources.pages")} />
            </>
          ) : (
            <FlagSetting
              {...field("read_only")}
              label={t("workflows.http.readOnly")}
              hint={t("workflows.http.readOnlyHint")}
            />
          )}
          {s.method === "POST" ? (
            <FlagSetting
              {...field("graphql")}
              label={t("workflows.http.graphql")}
              hint={t("workflows.http.graphqlHint")}
            />
          ) : null}
          {s.graphql ? (
            <FlagSetting {...field("partial_data")} label={t("workflows.http.partialData")} />
          ) : null}
        </div>
      </Disclosure>
    </>
  );
}

const NO_CREDENTIAL = "none";

/** Which saved credential goes with the request. An imported step has "" until someone chooses, which blocks publishing. */
export function CredentialSetting({
  value,
  issue,
  onChange,
  required = false,
}: {
  value: unknown;
  /** The step does nothing without one. */
  required?: boolean;
  issue: ReturnType<SettingsProps["issueOf"]>;
  onChange: (id: string | null) => void;
}) {
  const { t } = useTranslation();
  const credentials = useHttpCredentials();
  return (
    <>
      <ChoiceSetting
        label={t("workflows.http.credential")}
        hint={t("workflows.http.credentialHint")}
        value={required ? value : (value ?? NO_CREDENTIAL)}
        issue={issue}
        options={[
          ...(required ? [] : [{ value: NO_CREDENTIAL, label: t("workflows.http.noCredential") }]),
          ...(credentials.data ?? []).map((c) => ({ value: c.id, label: c.name })),
        ]}
        onChange={(id) => onChange(id === NO_CREDENTIAL ? null : id)}
      />
      {credentials.data?.length === 0 ? (
        <p className="text-xs text-muted">
          {t("workflows.http.noCredentials")}{" "}
          <Link href={ROUTES.connections} className="text-primary hover:underline">
            {t("nav.connections")}
          </Link>
        </p>
      ) : null}
    </>
  );
}
