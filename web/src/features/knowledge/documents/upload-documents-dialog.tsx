"use client";

import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  Button,
  CheckboxField,
  DialogClose,
  DialogContent,
  DialogRoot,
  DialogTrigger,
  FormError,
} from "@/shared/ui";

import { KnowledgeConfigStrip } from "../knowledge-config-strip";
import { formatAcceptedExtensions } from "../knowledge-constants";
import { useUploadDocument, useUploadLimits } from "../knowledge-queries";

/** Upload dialog that previews the active indexing config and lets admins defer indexing. */
export function UploadDocumentsDialog({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
  const upload = useUploadDocument(kb.id);
  const limits = useUploadLimits();
  const accepted = formatAcceptedExtensions(limits.data?.allowed_extensions);
  const inputRef = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [files, setFiles] = useState<File[]>([]);
  const [skipIndex, setSkipIndex] = useState(false);
  const [failures, setFailures] = useState<string[]>([]);
  const [uploading, setUploading] = useState(false);

  const totalBytes = files.reduce((sum, file) => sum + file.size, 0);

  function handleOpenChange(next: boolean) {
    if (uploading) return;
    setOpen(next);
    if (!next) {
      setFiles([]);
      setFailures([]);
      setSkipIndex(false);
    }
  }

  function addFiles(list: FileList | null) {
    if (!list?.length) return;
    // Clearing the input empties this same list, possibly before the state updater runs.
    const picked = Array.from(list);
    setFiles((prev) => [...prev, ...picked]);
    setFailures([]);
    if (inputRef.current) inputRef.current.value = "";
  }

  async function submit() {
    if (!files.length || uploading) return;
    setUploading(true);
    const failed: string[] = [];
    const remaining: File[] = [];
    for (const file of files) {
      try {
        await upload.mutateAsync({
          path: { kb_id: kb.id },
          query: { auto_index: !skipIndex },
          body: { file },
        });
      } catch (error) {
        failed.push(`${file.name}: ${errorText(error)}`);
        remaining.push(file);
      }
    }
    setUploading(false);
    if (failed.length === 0) {
      setFiles([]);
      setFailures([]);
      setSkipIndex(false);
      setOpen(false);
      return;
    }
    setFiles(remaining);
    setFailures(failed);
  }

  return (
    <DialogRoot open={open} onOpenChange={handleOpenChange}>
      <DialogTrigger render={<Button>{t("knowledge.documents.upload")}</Button>} />
      <DialogContent
        title={t("knowledge.uploadDialog.title")}
        description={t("knowledge.uploadDialog.description")}
        size="xl"
      >
        <div className="flex flex-col gap-5">
          <KnowledgeConfigStrip kb={kb} />
          <div className="flex flex-col gap-2.5">
            <label className="flex cursor-pointer flex-col items-center justify-center gap-1.5 rounded-control border border-dashed border-border bg-background/40 px-6 py-7 text-center transition-colors hover:border-primary/60 hover:bg-background/70 has-disabled:pointer-events-none has-disabled:opacity-50">
              <span className="text-sm font-medium text-foreground">
                {t("knowledge.uploadDialog.chooseFiles")}
              </span>
              <span className="text-xs leading-relaxed text-muted">{accepted}</span>
              <input
                ref={inputRef}
                type="file"
                multiple
                className="sr-only"
                accept={accepted}
                disabled={uploading}
                onChange={(event) => addFiles(event.target.files)}
              />
            </label>
            {files.length > 0 ? (
              <SelectedFileList
                files={files}
                totalLabel={format.bytes(totalBytes)}
                formatBytes={format.bytes}
                disabled={uploading}
                onRemove={(index) =>
                  setFiles((prev) => prev.filter((_, itemIndex) => itemIndex !== index))
                }
              />
            ) : null}
          </div>
          <div className="flex flex-col gap-1.5 rounded-control border border-border/70 bg-background/40 px-3.5 py-3">
            <CheckboxField
              name="skip_index"
              label={t("knowledge.uploadDialog.skipIndex")}
              checked={skipIndex}
              disabled={uploading}
              onCheckedChange={setSkipIndex}
            />
            <p className="pl-6 text-xs leading-relaxed text-muted">
              {t("knowledge.uploadDialog.skipIndexHint")}
            </p>
          </div>
          {failures.length ? <FormError>{failures.join(" · ")}</FormError> : null}
          <div className="flex justify-end gap-2 pt-1">
            <DialogClose
              render={
                <Button variant="secondary" disabled={uploading}>
                  {t("common.cancel")}
                </Button>
              }
            />
            <Button disabled={!files.length || uploading} onClick={() => void submit()}>
              {uploading
                ? t("knowledge.wizard.uploading")
                : skipIndex
                  ? t("knowledge.uploadDialog.uploadOnly")
                  : t("knowledge.uploadDialog.uploadAndIndex")}
            </Button>
          </div>
        </div>
      </DialogContent>
    </DialogRoot>
  );
}

function SelectedFileList({
  files,
  totalLabel,
  formatBytes,
  disabled,
  onRemove,
}: {
  files: File[];
  totalLabel: string;
  formatBytes: (bytes: number) => string;
  disabled: boolean;
  onRemove: (index: number) => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-2 rounded-control border border-border bg-background/50 p-3 text-xs">
      <div className="flex items-center justify-between text-muted">
        <span>{t("knowledge.uploadDialog.selectedCount", { count: files.length })}</span>
        <span className="tabular-nums">{totalLabel}</span>
      </div>
      <ul className="flex max-h-44 flex-col divide-y divide-border overflow-y-auto">
        {files.map((file, index) => (
          <li
            key={`${file.name}-${file.size}-${index}`}
            className="flex items-center justify-between gap-3 py-1.5"
          >
            <span className="min-w-0 truncate text-foreground">{file.name}</span>
            <span className="flex shrink-0 items-center gap-2 text-muted tabular-nums">
              {formatBytes(file.size)}
              <button
                type="button"
                disabled={disabled}
                onClick={() => onRemove(index)}
                className="cursor-pointer text-danger hover:underline disabled:opacity-50"
              >
                {t("common.remove")}
              </button>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
