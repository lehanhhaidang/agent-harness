"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  createWorkflowTableMutation,
  listWorkflowTablesOptions,
  listWorkflowTablesQueryKey,
  downloadWorkflowFileOptions,
  getWorkflowFileOptions,
  uploadWorkflowFileMutation,
  type TableSchema,
} from "@/shared/api";
import { Button, Disclosure, Field, FileButton, FormError, Input } from "@/shared/ui";
import {
  ChoiceSetting,
  FlagSetting,
  Group,
  JsonSetting,
  NumberSetting,
  TextSetting,
} from "./node-fields";
import { SourceSetting } from "./path-fields";
import type { SettingsProps } from "./node-settings";
import { HttpSettings } from "./http-settings";
import { resourceDefaults } from "./resource-config";
import { record } from "./transform-config";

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
          <pre className="mt-1 overflow-x-scroll rounded-control bg-foreground/5 p-2">
            {JSON.stringify(current.columns, null, 2)}
          </pre>
        </div>
      ) : null}
      <Disclosure variant="inline" title={t("workflows.resources.newTable")}>
        <form
          className="flex flex-col gap-4"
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
          <Field label={t("workflows.resources.name")}>
            <Input name="name" required />
          </Field>
          <Field label={t("workflows.resources.key")}>
            <Input name="key" required defaultValue="id" />
          </Field>
          <Field label={t("workflows.resources.schema")}>
            <Input name="columns" required defaultValue='{"id":"string","score":"number"}' />
          </Field>
          {invalid || add.isError ? (
            <FormError>{t("workflows.resources.invalid")}</FormError>
          ) : null}
          <Button type="submit" disabled={add.isPending}>
            {t("workflows.resources.create")}
          </Button>
        </form>
      </Disclosure>
    </>
  );
}

function Advanced({ props, names }: { props: SettingsProps; names: string[] }) {
  const { t } = useTranslation();
  const data = Object.fromEntries(
    names.map((name) => [name, props.settings[name] ?? resourceDefaults[props.node.type]?.[name]]),
  );
  return (
    <JsonSetting
      label={t("workflows.resources.advanced")}
      value={data}
      onChange={(next) => {
        const parsed = record(next);
        props.onChange({
          ...props.settings,
          ...Object.fromEntries(names.map((name) => [name, parsed[name]])),
        });
      }}
    />
  );
}

function Upload({ settings, onChange }: SettingsProps) {
  const { t } = useTranslation();
  // The API checks the file; the request check is off because the generated one takes a file for text and refuses it.
  const upload = useMutation(uploadWorkflowFileMutation({ requestValidator: undefined }));
  const fileId = typeof settings.file_id === "string" ? settings.file_id : null;
  return (
    <>
      <Group label={t("workflows.resources.upload")}>
        <FileButton
          disabled={upload.isPending}
          onFile={(file) =>
            upload.mutate(
              { body: { file } },
              {
                onSuccess: (result) =>
                  onChange({ ...settings, file_id: result.file_id, source: undefined }),
              },
            )
          }
        >
          {t(fileId ? "workflows.resources.replaceFile" : "workflows.resources.chooseFile")}
        </FileButton>
        {fileId ? <UploadedFile fileId={fileId} /> : null}
      </Group>
      {upload.isError ? <FormError>{t("workflows.resources.failure")}</FormError> : null}
    </>
  );
}

/** The file a step reads: its name, how long it is kept, and its download. */
function UploadedFile({ fileId }: { fileId: string }) {
  const { t } = useTranslation();
  const file = useQuery(getWorkflowFileOptions({ path: { file_id: fileId } }));
  if (file.isError) {
    // Only the server saying so means the file is gone; anything else may pass.
    const gone = JSON.stringify(file.error).includes('"file_missing"');
    return <FormError>{t(gone ? "workflows.resources.fileGone" : "errors.unknown")}</FormError>;
  }
  if (!file.data) return null;
  return (
    <>
      <WorkflowFileLinks value={file.data} />
      <p className="text-xs text-muted">{t("workflows.resources.keptWhileUsed")}</p>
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
      {failed ? <FormError>{t("workflows.resources.failure")}</FormError> : null}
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

const FILE_FORMATS = [
  { value: "csv", label: "CSV" },
  { value: "xlsx", label: "XLSX" },
  { value: "json", label: "JSON" },
  { value: "md", label: "Markdown" },
];

/** Another file format: the filename's ending follows, and only the inputs that format reads are kept. */
function withFormat(settings: Record<string, unknown>, format: string) {
  const filename = String(settings.filename ?? "").replace(/\.(csv|xlsx|json|md)$/i, `.${format}`);
  if (format === "md")
    return { ...settings, format, filename, source: undefined, columns: undefined };
  const source = settings.source ?? resourceDefaults.convert_to_file.source;
  return { ...settings, format, filename, source, text: undefined };
}

export function ResourceSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const { node } = props;
  const kind = node.type;
  // A setting that was never written shows what the node will use.
  const s: Record<string, unknown> = { ...resourceDefaults[kind], ...props.settings };
  const writesText = kind === "convert_to_file" && s.format === "md";
  const field = (key: string) => ({
    value: s[key],
    issue: props.issueOf(key),
    onChange: (v: unknown) =>
      // A Markdown file is made from text, so the default input must not be saved with it.
      props.onChange({ ...s, ...(writesText ? { source: undefined } : {}), [key]: v }),
  });
  const text = (key: "url" | "filename" | "text", multiline = false) => (
    <TextSetting
      {...field(key)}
      inputKey={node.key + key}
      label={t(`workflows.resources.${key}`)}
      variables={props.variables}
      multiline={multiline}
    />
  );
  const flag = (key: "only_new" | "split" | "empty_as_null" | "decompress") => (
    <FlagSetting {...field(key)} label={t(`workflows.resources.${key}`)} />
  );
  const number = (key: "offset" | "limit") => (
    <NumberSetting
      {...field(key)}
      label={t(`workflows.resources.${key}`)}
      min={key === "offset" ? 0 : 1}
      max={Number.MAX_SAFE_INTEGER}
    />
  );
  const pick = (key: "operation", options: string[], labels?: string[]) => (
    <ChoiceSetting
      {...field(key)}
      label={t(`workflows.resources.${key}`)}
      options={options.map((value, i) => ({ value, label: labels?.[i] ?? value.toUpperCase() }))}
    />
  );
  return (
    <>
      {s.operation !== "search" && !writesText ? (
        <SourceSetting
          {...props}
          optional={["http_request", "rss_feed_read", "extract_from_file"].includes(kind)}
          onChange={(next) => props.onChange(next.source ? { ...next, file_id: undefined } : next)}
        />
      ) : null}
      {kind === "http_request" ? <HttpSettings {...props} settings={s} /> : null}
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
          <ChoiceSetting
            {...field("format")}
            label={t("workflows.resources.format")}
            options={FILE_FORMATS}
            onChange={(format) => props.onChange(withFormat(s, format))}
          />
          {writesText ? text("text", true) : null}
          {text("filename")}
          {writesText ? null : <Advanced key={node.key} props={props} names={["columns"]} />}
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
