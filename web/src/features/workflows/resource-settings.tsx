"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  createWorkflowTableMutation,
  listWorkflowTablesOptions,
  listWorkflowTablesQueryKey,
  downloadWorkflowFileOptions,
  uploadWorkflowFileMutation,
  type TableSchema,
} from "@/shared/api";
import { Button, Input } from "@/shared/ui";
import { ChoiceSetting, FlagSetting, TextSetting, NumberSetting } from "./node-fields";
import type { SettingsProps } from "./node-settings";
import { resourceDefaults } from "./resource-config";

function Source(props: SettingsProps) {
  const { t } = useTranslation();
  const { settings: s, upstream = [], onChange } = props;
  const source = s.source as
    | { node_key: string; path: (number | string)[]; port: string }
    | undefined;
  const nodes = upstream.map((n) => ({ value: n.key, label: n.title || n.key }));
  return (
    <>
      <ChoiceSetting
        label={t("workflows.resources.source")}
        value={source?.node_key || "_"}
        issue={props.issueOf("source")}
        options={[{ value: "_", label: t("workflows.resources.unbound") }, ...nodes]}
        onChange={(key) =>
          onChange({
            ...s,
            file_id: undefined,
            source: key === "_" ? undefined : { node_key: key, path: ["items"], port: "out" },
          })
        }
      />
      {source?.node_key ? (
        <>
          <label>
            {t("workflows.resources.path")}
            <Input
              value={source.path.join(".")}
              onChange={(e) =>
                onChange({
                  ...s,
                  source: {
                    ...source,
                    path: e.target.value.split(".").map((p) => (/^\d+$/.test(p) ? Number(p) : p)),
                  },
                })
              }
            />
          </label>
          <label>
            {t("workflows.resources.port")}
            <Input
              value={source.port}
              onChange={(e) => onChange({ ...s, source: { ...source, port: e.target.value } })}
            />
          </label>
        </>
      ) : null}
    </>
  );
}

function TablePicker({ settings, onChange, issueOf }: SettingsProps) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const tables = useQuery(listWorkflowTablesOptions());
  const add = useMutation({
    ...createWorkflowTableMutation(),
    onSuccess: () => client.invalidateQueries({ queryKey: listWorkflowTablesQueryKey() }),
  });
  const [invalid, setInvalid] = useState(false);
  const current = tables.data?.find((v) => v.id === settings.table_id);
  return (
    <>
      <ChoiceSetting
        label={t("workflows.resources.table")}
        issue={issueOf("table_id")}
        value={settings.table_id}
        options={(tables.data ?? []).map((v) => ({ value: v.id, label: v.name }))}
        onChange={(id) =>
          onChange({
            ...settings,
            table_id: id,
            schema_version: tables.data?.find((v) => v.id === id)?.schema_version,
          })
        }
      />
      {current ? (
        <div className="text-xs text-muted">
          {t("workflows.resources.key")} · {current.key}
          <pre className="overflow-auto">{JSON.stringify(current.columns, null, 2)}</pre>
        </div>
      ) : null}
      <details>
        <summary>{t("workflows.resources.newTable")}</summary>
        <form
          className="grid gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const fields = new FormData(e.currentTarget);
            try {
              const columns = JSON.parse(String(fields.get("columns"))) as TableSchema["columns"];
              setInvalid(false);
              add.mutate(
                {
                  body: {
                    name: String(fields.get("name")),
                    key: String(fields.get("key")),
                    columns,
                  },
                },
                {
                  onSuccess: (table) =>
                    onChange({
                      ...settings,
                      table_id: table.id,
                      schema_version: table.schema_version,
                    }),
                },
              );
            } catch {
              setInvalid(true);
            }
          }}
        >
          <label>
            {t("workflows.resources.name")}
            <Input name="name" required />
          </label>
          <label>
            {t("workflows.resources.key")}
            <Input name="key" required defaultValue="id" />
          </label>
          <label>
            {t("workflows.resources.schema")}
            <Input name="columns" required defaultValue='{"id":"string","score":"number"}' />
          </label>
          {invalid || add.isError ? (
            <span role="alert">{t("workflows.resources.invalid")}</span>
          ) : null}
          <Button type="submit" disabled={add.isPending}>
            {t("workflows.resources.create")}
          </Button>
        </form>
      </details>
    </>
  );
}

function Advanced({ props, names }: { props: SettingsProps; names: string[] }) {
  const { t } = useTranslation();
  const [bad, setBad] = useState(false);
  const data = Object.fromEntries(
    names.map((name) => [name, props.settings[name] ?? resourceDefaults[props.node.type]?.[name]]),
  );
  return (
    <label>
      {t("workflows.resources.advanced")}
      <textarea
        className="w-full rounded-md border border-border p-2 font-mono text-xs"
        rows={9}
        defaultValue={JSON.stringify(data, null, 2)}
        onChange={(e) => {
          try {
            const parsed = JSON.parse(e.target.value);
            if (
              !parsed ||
              Array.isArray(parsed) ||
              typeof parsed !== "object" ||
              Object.keys(parsed).some((k) => !names.includes(k))
            )
              throw new Error();
            props.onChange({
              ...props.settings,
              ...Object.fromEntries(names.map((n) => [n, parsed[n]])),
            });
            setBad(false);
          } catch {
            setBad(true);
          }
        }}
      />
      {bad ? <span role="alert">{t("workflows.resources.invalid")}</span> : null}
    </label>
  );
}

function Upload({ settings, onChange }: SettingsProps) {
  const { t } = useTranslation();
  const upload = useMutation(uploadWorkflowFileMutation());
  return (
    <>
      <label>
        {t("workflows.resources.upload")}
        <Input
          type="file"
          disabled={upload.isPending}
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file)
              upload.mutate(
                { body: { file } },
                {
                  onSuccess: (result) =>
                    onChange({ ...settings, file_id: result.file_id, source: undefined }),
                },
              );
          }}
        />
      </label>
      {upload.isError ? <span role="alert">{t("workflows.resources.failure")}</span> : null}
      {settings.file_id ? <WorkflowFileLinks value={settings} /> : null}
    </>
  );
}

function fileRefs(value: unknown): Map<string, string> {
  const files = new Map<string, string>();
  function visit(v: unknown) {
    if (!v || typeof v !== "object") return;
    if ("file_id" in v && typeof v.file_id === "string" && /^[a-f0-9-]{36}$/i.test(v.file_id))
      files.set(v.file_id, "name" in v ? String(v.name) : v.file_id);
    else Object.values(v).forEach(visit);
  }
  visit(value);
  return files;
}

export function WorkflowFileLinks({ value }: { value: unknown }) {
  const { t } = useTranslation();
  const client = useQueryClient();
  const [failed, setFailed] = useState(false);
  return (
    <>
      {[...fileRefs(value)].map(([id, name]) => (
        <Button
          key={id}
          type="button"
          variant="secondary"
          onClick={async () => {
            try {
              const data = await client.fetchQuery({
                ...downloadWorkflowFileOptions({ path: { file_id: id }, parseAs: "blob" }),
                staleTime: 0,
                gcTime: 0,
                retry: false,
              });
              saveBlob(data, name);
              setFailed(false);
            } catch {
              setFailed(true);
            }
          }}
        >
          {t("workflows.resources.download")} · {name}
        </Button>
      ))}
      {failed ? <span role="alert">{t("workflows.resources.failure")}</span> : null}
    </>
  );
}

export function saveBlob(data: Blob, name: string) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(data);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

export function ResourceSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const { settings: s, node } = props;
  const kind = node.type;
  const field = (key: string) => ({
    value: s[key],
    issue: props.issueOf(key),
    onChange: (v: unknown) => props.onChange({ ...s, [key]: v }),
  });
  const text = (key: "url" | "filename") => (
    <TextSetting
      {...field(key)}
      inputKey={node.key + key}
      label={t(`workflows.resources.${key}`)}
      variables={props.variables}
    />
  );
  const flag = (key: "only_new" | "split" | "empty_as_null" | "decompress") => (
    <FlagSetting {...field(key)} label={t(`workflows.resources.${key}`)} />
  );
  const number = (key: "pages" | "offset" | "limit") => (
    <NumberSetting
      {...field(key)}
      label={t(`workflows.resources.${key}`)}
      min={key === "offset" ? 0 : 1}
      max={Number.MAX_SAFE_INTEGER}
    />
  );
  const pick = (
    key: "method" | "response" | "format" | "operation",
    options: string[],
    labels?: string[],
  ) => (
    <ChoiceSetting
      {...field(key)}
      label={t(`workflows.resources.${key}`)}
      options={options.map((value, i) => ({ value, label: labels?.[i] ?? value.toUpperCase() }))}
    />
  );
  return (
    <>
      {s.operation !== "search" ? <Source {...props} /> : null}
      {kind === "http_request" ? (
        <>
          {pick("method", ["GET", "POST", "PUT", "PATCH", "DELETE"])}
          {text("url")}
          {pick(
            "response",
            ["json", "text", "file"],
            ["JSON", t("workflows.resources.text"), t("workflows.resources.binary")],
          )}
          {s.response === "file" ? text("filename") : null}
          {number("pages")}
          <Advanced
            key={node.key}
            props={props}
            names={[
              "query",
              "headers",
              "body",
              "graphql",
              "partial_data",
              "next_path",
              "cursor_param",
            ]}
          />
        </>
      ) : null}
      {kind === "rss_feed_read" ? (
        <>
          {text("url")}
          {flag("only_new")}
        </>
      ) : null}
      {kind === "extract_from_file" ? (
        <>
          <Upload {...props} />
          {flag("split")}
          {flag("empty_as_null")}
        </>
      ) : null}
      {kind === "convert_to_file" ? (
        <>
          {pick("format", ["csv", "xlsx", "json"])}
          {text("filename")}
          <Advanced key={node.key} props={props} names={["columns"]} />
        </>
      ) : null}
      {kind === "compression" ? (
        <>
          {flag("decompress")}
          {!s.decompress ? text("filename") : null}
        </>
      ) : null}
      {kind === "data_table" ? (
        <>
          <TablePicker {...props} />
          {pick(
            "operation",
            ["insert", "update", "upsert", "delete", "search"],
            (["insert", "update", "upsert", "delete", "search"] as const).map((k) =>
              t(`workflows.resources.${k}`),
            ),
          )}
          {s.operation === "search" ? (
            <>
              {number("offset")}
              {number("limit")}
              <Advanced key={node.key} props={props} names={["where"]} />
            </>
          ) : null}
        </>
      ) : null}
    </>
  );
}
