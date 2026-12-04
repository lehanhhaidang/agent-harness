"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type ChunkPreviewResponse,
  type PendingFileResponse,
  type ReaderKind,
  useApiErrorText,
} from "@/shared/api";
import { Button, FormError, Panel, SelectField } from "@/shared/ui";

import { type ChunkMode, readChunking } from "../knowledge-settings-fields";
import { usePreviewChunks } from "../knowledge-queries";

/**
 * Shows how one uploaded file would be cut with the settings currently in the form.
 * `readForm` returns the form's values at the moment of the click.
 */
export function ChunkPreviewPanel({
  files,
  mode,
  readForm,
}: {
  files: PendingFileResponse[];
  mode: ChunkMode;
  readForm: () => FormData | null;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const preview = usePreviewChunks();
  const [fileId, setFileId] = useState(files[0]?.id ?? "");

  function run() {
    const form = readForm();
    if (!form || !fileId) return;
    preview.mutate({
      path: { file_id: fileId },
      body: {
        chunking: readChunking(form, mode),
        reader: (form.get("reader") ?? "builtin") as ReaderKind,
      },
    });
  }

  if (!files.length) return null;
  return (
    <Panel
      title={t("knowledge.wizard.previewTitle")}
      description={t("knowledge.wizard.previewHint")}
      actions={
        <Button variant="secondary" onClick={run} disabled={preview.isPending}>
          {preview.isPending ? t("common.loading") : t("knowledge.wizard.preview")}
        </Button>
      }
    >
      <SelectField
        label={t("knowledge.wizard.previewFile")}
        value={fileId}
        onChange={(e) => setFileId(e.target.value)}
      >
        {files.map((file) => (
          <option key={file.id} value={file.id}>
            {file.name}
          </option>
        ))}
      </SelectField>
      <FormError>{preview.isError ? errorText(preview.error) : null}</FormError>
      {preview.data ? <PreviewResult preview={preview.data} /> : null}
    </Panel>
  );
}

function PreviewResult({ preview }: { preview: ChunkPreviewResponse }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted">
        {t("knowledge.wizard.previewSummary", {
          total: preview.total_chunks,
          shown: preview.chunks.length,
          chars: preview.char_count,
        })}
      </p>
      {preview.warnings.map((warning) => (
        <p key={warning} className="text-sm text-danger">
          {t(`knowledge.warnings.${warning}`, { defaultValue: warning })}
        </p>
      ))}
      <ol className="flex flex-col gap-2">
        {preview.chunks.map((chunk) => (
          <li key={chunk.position} className="rounded-control border border-border p-3 text-sm">
            <p className="mb-1 text-xs text-muted">
              #{chunk.position}
              {chunk.page ? ` · ${t("knowledge.page", { page: chunk.page })}` : ""}
              {chunk.children.length
                ? ` · ${t("knowledge.wizard.children", { count: chunk.children.length })}`
                : ""}
            </p>
            <p className="whitespace-pre-wrap">{chunk.content}</p>
          </li>
        ))}
      </ol>
    </div>
  );
}
