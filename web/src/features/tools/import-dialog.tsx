"use client";

import { useState, type ChangeEvent, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { type ImportPreviewResponse, type ToolImportResponse, useApiErrorText } from "@/shared/api";
import {
  Badge,
  Button,
  CheckboxField,
  DialogContent,
  DialogRoot,
  Field,
  FieldControl,
  FormError,
  formText,
  SkeletonLines,
  TextareaField,
} from "@/shared/ui";

import { AuthFields, readAuth } from "./auth-fields";
import { useCreateImport, usePreviewImport, useToolImport, useUpdateImport } from "./tool-queries";
import { ToolHints } from "./tool-row";

type Source = { name: string; url: string | null; document: string | null };

/** Two steps: read the document, then choose which operations become tools. Nothing is saved before the second. */
export function ImportDialog({ existing }: { existing?: ToolImportResponse }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant={existing ? "secondary" : "primary"} onClick={() => setOpen(true)}>
        {t(existing ? "tools.openapi.update" : "tools.openapi.add")}
      </Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent
          title={t(existing ? "tools.openapi.updateTitle" : "tools.openapi.addTitle")}
          description={t("tools.openapi.description")}
          className="sm:max-w-2xl!"
        >
          <ImportSteps existing={existing} onClose={() => setOpen(false)} />
        </DialogContent>
      </DialogRoot>
    </>
  );
}

function ImportSteps({
  existing,
  onClose,
}: {
  existing: ToolImportResponse | undefined;
  onClose: () => void;
}) {
  const preview = usePreviewImport();
  const [source, setSource] = useState<Source | null>(null);
  if (source && preview.data) {
    return (
      <ChooseOperations
        existing={existing}
        source={source}
        preview={preview.data}
        onBack={preview.reset}
        onDone={onClose}
      />
    );
  }
  return (
    <ReadDocument
      name={existing?.name ?? source?.name ?? ""}
      preview={preview}
      onCancel={onClose}
      onRead={(next) => {
        setSource(next);
        preview.mutate({ body: next });
      }}
    />
  );
}

function ReadDocument({
  name,
  preview,
  onRead,
  onCancel,
}: {
  name: string;
  preview: { isPending: boolean; isError: boolean; error: unknown };
  onRead: (source: Source) => void;
  onCancel: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [text, setText] = useState("");
  const [missing, setMissing] = useState(false);

  async function readFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) setText(await file.text());
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const url = formText(form, "url").trim();
    const given = Boolean(text.trim()) !== Boolean(url);
    setMissing(!given);
    if (!given) return;
    onRead({
      name: formText(form, "name").trim(),
      url: url || null,
      document: url ? null : text,
    });
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <Field label={t("fields.name")} description={t("tools.openapi.nameHint")}>
        <FieldControl name="name" required maxLength={100} defaultValue={name} />
      </Field>
      <Field label={t("tools.openapi.url")}>
        <FieldControl name="url" type="url" placeholder="https://api.example.com/openapi.json" />
      </Field>
      <TextareaField
        label={t("tools.openapi.document")}
        rows={8}
        value={text}
        onChange={(event) => setText(event.target.value)}
      />
      <label className="flex flex-col gap-1.5 text-sm font-medium">
        {t("tools.openapi.file")}
        <input
          type="file"
          accept=".json,.yaml,.yml"
          onChange={(event) => void readFile(event)}
          className="text-sm font-normal"
        />
      </label>
      <FormError>{missing ? t("tools.openapi.oneSource") : null}</FormError>
      <FormError>{preview.isError ? errorText(preview.error) : null}</FormError>
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onCancel}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" disabled={preview.isPending}>
          {t(preview.isPending ? "tools.openapi.reading" : "tools.openapi.read")}
        </Button>
      </div>
    </form>
  );
}

function ChooseOperations({
  existing,
  source,
  preview,
  onBack,
  onDone,
}: {
  existing: ToolImportResponse | undefined;
  source: Source;
  preview: ImportPreviewResponse;
  onBack: () => void;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateImport();
  const update = useUpdateImport();
  const stored = useToolImport(existing?.id, true);
  const save = existing ? update : create;
  const kept = new Set(existing?.operations.map((operation) => operation.operation_id));
  const [chosen, setChosen] = useState(
    () =>
      new Set(
        preview.operations
          .map((operation) => operation.operation_id)
          .filter((id) => !existing || kept.has(id)),
      ),
  );

  function toggle(id: string, checked: boolean) {
    const next = new Set(chosen);
    if (checked) next.add(id);
    else next.delete(id);
    setChosen(next);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = {
      ...source,
      server_url: formText(form, "server_url").trim(),
      operations: [...chosen],
      auth: readAuth(form),
    };
    const done = { onSuccess: onDone };
    if (existing) update.mutate({ path: { import_id: existing.id }, body }, done);
    else create.mutate({ body }, done);
  }

  if (existing && !stored.data) return <SkeletonLines rows={3} label={t("common.loading")} />;
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      {preview.warnings.map((warning) => (
        <p key={warning} className="text-xs text-warning">
          {warning}
        </p>
      ))}
      <Field label={t("tools.openapi.server")}>
        <FieldControl
          name="server_url"
          type="url"
          required
          defaultValue={existing?.server_url ?? preview.server_url ?? ""}
        />
      </Field>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-2 text-sm font-medium">
          {t("tools.openapi.operations", { count: chosen.size, total: preview.operations.length })}
        </legend>
        <ul className="flex max-h-72 flex-col gap-2 overflow-y-auto rounded-control border border-border p-3">
          {preview.operations.map((operation) => (
            <li key={operation.operation_id} className="flex flex-col gap-0.5">
              <span className="flex flex-wrap items-center gap-2">
                <CheckboxField
                  label={
                    <code className="text-xs">
                      {operation.method} {operation.path}
                    </code>
                  }
                  checked={chosen.has(operation.operation_id)}
                  onCheckedChange={(checked) => toggle(operation.operation_id, checked === true)}
                />
                <ToolHints hints={operation.hints} />
                {existing && !kept.has(operation.operation_id) ? (
                  <Badge tone="success">{t("tools.openapi.new")}</Badge>
                ) : null}
              </span>
              <span className="pl-6 text-xs text-muted">{operation.description}</span>
            </li>
          ))}
        </ul>
      </fieldset>
      <AuthFields auth={stored.data?.auth} />
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onBack}>
          {t("tools.openapi.back")}
        </Button>
        <Button type="submit" disabled={save.isPending || chosen.size === 0}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}
