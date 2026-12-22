"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import {
  importWorkflowPackageMutation,
  listWorkflowsQueryKey,
  previewWorkflowPackageMutation,
  type Package,
  type Preview,
} from "@/shared/api";
import {
  Button,
  DialogRoot,
  DialogContent,
  DialogClose,
  FileButton,
  Input,
  FormError,
} from "@/shared/ui";

type Raw = Record<string, unknown>;

function ImportForm({ value, preview }: { value: Raw; preview: Preview }) {
  const { t } = useTranslation();
  const router = useRouter();
  const client = useQueryClient();
  const [requestId] = useState(() => crypto.randomUUID());
  const confirm = useMutation({
    ...importWorkflowPackageMutation(),
    onSuccess: () => client.invalidateQueries({ queryKey: listWorkflowsQueryKey() }),
  });
  return (
    <form
      className="grid gap-3 text-sm"
      onSubmit={(event) => {
        event.preventDefault();
        const mapping: Record<string, string> = {};
        for (const [key, val] of new FormData(event.currentTarget))
          if (val) mapping[key] = String(val);
        confirm.mutate(
          {
            body: {
              package: value,
              preview_id: preview.preview_id,
              request_id: requestId,
              mapping,
            },
          },
          { onSuccess: (id) => router.push(`/workflows/${id}`) },
        );
      }}
    >
      <h3 className="font-medium">{String(value.name)}</h3>
      <pre className="max-h-60 overflow-x-scroll overflow-y-auto rounded-lg border border-border p-3 text-xs">
        {JSON.stringify(value.graph, null, 2)}
      </pre>
      {preview.dependencies.map((slot) => {
        const choices = preview.choices.filter(
          (c) => c.kind === slot.kind && c.channel === slot.channel,
        );
        return (
          <label key={slot.alias} className="flex flex-col gap-1">
            {slot.alias} · {slot.channel || slot.kind}
            {slot.kind === "chat" ? (
              <Input name={slot.alias} placeholder={t("workflows.resources.unbound")} />
            ) : choices.length ? (
              <select name={slot.alias} className="rounded border border-border p-2">
                <option value="">{t("workflows.resources.unbound")}</option>
                {choices.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name} · {c.id.slice(0, 8)}
                  </option>
                ))}
              </select>
            ) : (
              <span className="text-xs text-muted">{t("workflows.resources.unavailable")}</span>
            )}
          </label>
        );
      })}
      {preview.warnings.length ? (
        <details>
          <summary>{t("workflows.resources.warning")}</summary>
          <pre className="overflow-x-scroll text-xs">{preview.warnings.join("\n")}</pre>
        </details>
      ) : null}
      {confirm.isError ? <FormError>{t("workflows.resources.failure")}</FormError> : null}
      <Button type="submit" disabled={confirm.isPending || confirm.isSuccess}>
        {t("workflows.resources.draft")}
      </Button>
    </form>
  );
}

export function ImportWorkflowButton({ template }: { template?: Package } = {}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [bad, setBad] = useState(false);
  const [fileName, setFileName] = useState<string>();
  const preview = useMutation(previewWorkflowPackageMutation());
  const error = preview.error as { detail?: { code?: string; path?: string } } | null;
  return (
    <>
      <Button
        variant={template ? "primary" : "secondary"}
        type="button"
        onClick={() => {
          setOpen(true);
          setBad(false);
          setFileName(undefined);
          preview.reset();
          if (template) preview.mutate({ body: template });
        }}
      >
        {template ? t("templates.use") : t("workflows.resources.import")}
      </Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent
          title={t("workflows.resources.preview")}
          description={t("workflows.resources.select")}
        >
          <div className="flex max-h-[70vh] flex-col gap-3 overflow-y-auto">
            {!template ? (
              <FileButton
                accept=".json,application/json"
                disabled={preview.isPending}
                fileName={fileName}
                onFile={async (file) => {
                  preview.reset();
                  setBad(false);
                  setFileName(file.name);
                  try {
                    const value = JSON.parse(await file.text());
                    if (!value || typeof value !== "object" || Array.isArray(value))
                      throw new Error();
                    preview.mutate({ body: value });
                  } catch {
                    setBad(true);
                  }
                }}
              >
                {t("workflows.resources.file")}
              </FileButton>
            ) : null}
            {bad || preview.isError ? (
              <FormError>
                {t("workflows.resources.invalid")} {error?.detail?.code} {error?.detail?.path}
              </FormError>
            ) : null}
            {open && preview.data && preview.variables?.body ? (
              <ImportForm
                key={preview.data.preview_id}
                preview={preview.data}
                value={preview.variables.body}
              />
            ) : null}
            <DialogClose render={<Button variant="secondary" />}>
              {t("workflows.close")}
            </DialogClose>
          </div>
        </DialogContent>
      </DialogRoot>
    </>
  );
}
