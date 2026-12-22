"use client";

import { useTranslation } from "react-i18next";

import { Disclosure } from "@/shared/ui";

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
/** The headers the API accepts; credentials never travel in a workflow's settings. */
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
    key: `${node.key}:${key}`,
    inputKey: `${node.key}:${key}`,
    label: t(`workflows.http.${key}`),
    nameLabel: t("workflows.http.name"),
    valueLabel: t("workflows.http.value"),
    variables,
  });
  const get = s.method === "GET";
  return (
    <>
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
        inputKey={`${node.key}url`}
        label={t("workflows.resources.url")}
        variables={variables}
      />
      <PairsSetting {...pairs("query")} />
      <PairsSetting {...pairs("headers")} names={HEADERS} hint={t("workflows.http.headersHint")} />
      {get ? null : (
        <JsonSetting
          key={`${node.key}:body`}
          {...field("body")}
          value={s.body ?? {}}
          label={t("workflows.http.body")}
          hint={t("workflows.http.bodyHint")}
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
