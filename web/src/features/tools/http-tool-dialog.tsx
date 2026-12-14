"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type HttpToolParameterRequest,
  type HttpToolRequest,
  type ToolImportDetailResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
  CheckboxField,
  Field,
  FieldControl,
  FormDialog,
  formText,
  SelectField,
  SkeletonLines,
  TextareaField,
} from "@/shared/ui";

import { AuthFields, readAuth } from "./auth-fields";
import { parseHeaders } from "./header-lines";
import { HeadersField } from "./mcp-server-dialog";
import { useCreateHttpTool, useToolImport, useUpdateHttpTool } from "./tool-queries";

const METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE"] as const;
const LOCATIONS = ["path", "query", "header", "body"] as const;
const TYPES = ["string", "number", "integer", "boolean"] as const;

type Row = { key: number; value: HttpToolParameterRequest };

/** Creates an HTTP tool, or edits one when `importId` is given. */
export function HttpToolDialog({ importId }: { importId?: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [opened, setOpened] = useState(false);
  const stored = useToolImport(importId, opened);
  const create = useCreateHttpTool();
  const update = useUpdateHttpTool();
  const save = importId ? update : create;
  const [rows, setRows] = useState<Row[] | null>(null);
  const [badHeaders, setBadHeaders] = useState(false);
  const form = stored.data?.http_form as Partial<HttpToolRequest> | null | undefined;
  const parameters =
    rows ?? (form?.parameters ?? []).map((value, key) => ({ key, value }) satisfies Row);
  const ready = !importId || stored.isSuccess;
  const problem = save.isError ? errorText(save.error) : null;

  return (
    <FormDialog
      wide
      label={t(importId ? "common.edit" : "tools.http.add")}
      submitLabel={t("common.save")}
      variant="secondary"
      title={t(importId ? "tools.http.editTitle" : "tools.http.addTitle")}
      description={t("tools.http.description")}
      cancelLabel={t("common.cancel")}
      pending={save.isPending || !ready}
      error={badHeaders ? t("tools.headersInvalid") : problem}
      onOpen={() => {
        save.reset();
        setRows(null);
        setBadHeaders(false);
        setOpened(true);
      }}
      onSubmit={(data, close) => {
        const headers = parseHeaders(formText(data, "headers"));
        setBadHeaders(headers === null);
        if (headers === null) return;
        const body: HttpToolRequest = {
          name: formText(data, "name").trim(),
          description: formText(data, "description").trim(),
          method: formText(data, "method") as HttpToolRequest["method"],
          url: formText(data, "url").trim(),
          parameters: parameters.map((row) => row.value),
          headers,
          auth: readAuth(data),
        };
        const done = { onSuccess: close };
        if (importId) update.mutate({ path: { import_id: importId }, body }, done);
        else create.mutate({ body }, done);
      }}
    >
      {ready ? (
        <HttpToolFields stored={stored.data} form={form}>
          <ParameterRows rows={parameters} onChange={setRows} />
        </HttpToolFields>
      ) : (
        <SkeletonLines rows={4} label={t("common.loading")} />
      )}
    </FormDialog>
  );
}

function HttpToolFields({
  stored,
  form,
  children,
}: {
  stored: ToolImportDetailResponse | undefined;
  form: Partial<HttpToolRequest> | null | undefined;
  children: React.ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <>
      <Field label={t("fields.name")} description={t("tools.http.nameHint")}>
        <FieldControl name="name" required maxLength={60} defaultValue={form?.name} />
      </Field>
      <TextareaField
        name="description"
        label={t("tools.modelDescription")}
        description={t("tools.modelDescriptionHint")}
        required
        maxLength={2000}
        defaultValue={form?.description}
      />
      <div className="grid gap-4 sm:grid-cols-[8rem_1fr]">
        <SelectField
          name="method"
          label={t("tools.http.method")}
          defaultValue={form?.method ?? "GET"}
          options={METHODS.map((value) => ({ value, label: value }))}
        />
        <Field label={t("tools.http.url")} description={t("tools.http.urlHint")}>
          <FieldControl
            name="url"
            required
            defaultValue={form?.url}
            placeholder="https://api.example.com/orders/{id}"
          />
        </Field>
      </div>
      {children}
      <HeadersField headers={stored?.headers} />
      <AuthFields auth={stored?.auth} />
    </>
  );
}

const NEW_PARAMETER: HttpToolParameterRequest = {
  name: "",
  type: "string",
  description: "",
  required: true,
  location: "query",
};

/** What the model fills in. */
function ParameterRows({ rows, onChange }: { rows: Row[]; onChange: (rows: Row[]) => void }) {
  const { t } = useTranslation();
  const change = (key: number, value: Partial<HttpToolParameterRequest>) =>
    onChange(
      rows.map((row) => (row.key === key ? { key, value: { ...row.value, ...value } } : row)),
    );
  return (
    <fieldset className="flex flex-col gap-3 rounded-control border border-border p-3">
      <legend className="px-1 text-sm font-medium">{t("tools.http.parameters")}</legend>
      <p className="text-xs text-muted">{t("tools.http.parametersHint")}</p>
      {rows.map(({ key, value }) => (
        <div key={key} className="flex flex-col gap-2 border-t border-border pt-3">
          <div className="grid gap-2 sm:grid-cols-3">
            <Field label={t("fields.name")}>
              <FieldControl
                required
                value={value.name}
                onChange={(event) => change(key, { name: event.target.value })}
              />
            </Field>
            <SelectField
              label={t("tools.http.location")}
              value={value.location}
              onValueChange={(next) =>
                change(key, { location: next as HttpToolParameterRequest["location"] })
              }
              options={LOCATIONS.map((option) => ({
                value: option,
                label: t(`tools.http.locations.${option}`),
              }))}
            />
            <SelectField
              label={t("tools.http.type")}
              value={value.type}
              onValueChange={(next) =>
                change(key, { type: next as HttpToolParameterRequest["type"] })
              }
              options={TYPES.map((option) => ({
                value: option,
                label: t(`tools.http.types.${option}`),
              }))}
            />
          </div>
          <Field label={t("tools.http.meaning")}>
            <FieldControl
              value={value.description}
              onChange={(event) => change(key, { description: event.target.value })}
            />
          </Field>
          <div className="flex items-center justify-between">
            <CheckboxField
              label={t("tools.required")}
              checked={value.required}
              onCheckedChange={(checked) => change(key, { required: checked === true })}
            />
            <Button
              variant="secondary"
              className="h-8 px-3"
              onClick={() => onChange(rows.filter((row) => row.key !== key))}
            >
              {t("common.remove")}
            </Button>
          </div>
        </div>
      ))}
      <Button
        variant="secondary"
        className="self-start"
        onClick={() =>
          onChange([
            ...rows,
            { key: Math.max(-1, ...rows.map((row) => row.key)) + 1, value: NEW_PARAMETER },
          ])
        }
      >
        {t("tools.http.addParameter")}
      </Button>
    </fieldset>
  );
}
