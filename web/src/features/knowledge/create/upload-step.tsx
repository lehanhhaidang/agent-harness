"use client";

import { type Dispatch, type DragEvent, type SetStateAction, useState } from "react";
import { useTranslation } from "react-i18next";

import { type PendingFileResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { Button, cx, FormError, Panel } from "@/shared/ui";

import { formatAcceptedExtensions } from "../knowledge-constants";
import {
  useDiscardKnowledgeFile,
  useUploadKnowledgeFile,
  useUploadLimits,
} from "../knowledge-queries";

/** Step 1: upload the files the new base will hold. Each file is checked and stored as it is added. */
export function UploadStep({
  files,
  onFilesChange,
  onNext,
}: {
  files: PendingFileResponse[];
  onFilesChange: Dispatch<SetStateAction<PendingFileResponse[]>>;
  onNext: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const upload = useUploadKnowledgeFile();
  const discard = useDiscardKnowledgeFile();
  const [failures, setFailures] = useState<string[]>([]);
  // Files may be added while others still upload; the mutation only knows its latest call.
  const [batches, setBatches] = useState(0);
  const uploading = batches > 0;

  async function add(list: FileList | null) {
    const picked = Array.from(list ?? []);
    if (!picked.length) return;
    if (!uploading) setFailures([]);
    setBatches((count) => count + 1);
    for (const file of picked) {
      try {
        const stored = await upload.mutateAsync({ body: { file } });
        onFilesChange((current) => [...current, stored]);
      } catch (error) {
        setFailures((current) => [...current, `${file.name}: ${errorText(error)}`]);
      }
    }
    setBatches((count) => count - 1);
  }

  function remove(file: PendingFileResponse) {
    discard.mutate({ path: { file_id: file.id } });
    onFilesChange((current) => current.filter((f) => f.id !== file.id));
  }

  return (
    <Panel title={t("knowledge.wizard.uploadTitle")} description={t("knowledge.wizard.uploadHint")}>
      <FileDropZone onFiles={(list) => void add(list)} />
      {uploading ? <p className="text-sm text-muted">{t("knowledge.wizard.uploading")}</p> : null}
      <FormError>{failures.length ? failures.join("\n") : null}</FormError>
      <PendingFileList files={files} onRemove={remove} />
      <div className="flex justify-end">
        <Button
          variant={files.length ? "primary" : "secondary"}
          onClick={onNext}
          disabled={uploading}
        >
          {files.length ? t("knowledge.wizard.next") : t("knowledge.wizard.skipEmpty")}
        </Button>
      </div>
    </Panel>
  );
}

/** A click-or-drop area for several files. Owns only the "dragging over" highlight. */
function FileDropZone({ onFiles }: { onFiles: (files: FileList | null) => void }) {
  const { t } = useTranslation();
  const limits = useUploadLimits();
  const accepted = formatAcceptedExtensions(limits.data?.allowed_extensions);
  const [dragging, setDragging] = useState(false);

  function drop(event: DragEvent<HTMLLabelElement>) {
    event.preventDefault();
    setDragging(false);
    onFiles(event.dataTransfer.files);
  }

  return (
    <label
      onDragOver={(event) => {
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={drop}
      className={cx(
        "flex cursor-pointer flex-col items-center gap-2 rounded-panel border-2 border-dashed p-8 text-center text-sm focus-within:outline-2 focus-within:outline-focus",
        dragging ? "border-primary bg-background" : "border-border",
      )}
    >
      <span className="font-medium">{t("knowledge.wizard.dropFiles")}</span>
      <span className="text-muted">{t("knowledge.wizard.fileTypes")}</span>
      <input
        type="file"
        multiple
        className="sr-only"
        accept={accepted}
        onChange={(event) => {
          onFiles(event.target.files);
          event.target.value = "";
        }}
      />
    </label>
  );
}

function PendingFileList({
  files,
  onRemove,
}: {
  files: PendingFileResponse[];
  onRemove: (file: PendingFileResponse) => void;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  if (!files.length) return null;
  return (
    <ul className="flex flex-col divide-y divide-border text-sm">
      {files.map((file) => (
        <li key={file.id} className="flex items-center justify-between gap-4 py-2">
          <span className="truncate">{file.name}</span>
          <span className="flex items-center gap-3 text-muted">
            {format.bytes(file.size_bytes)}
            <Button variant="secondary" onClick={() => onRemove(file)}>
              {t("common.remove")}
            </Button>
          </span>
        </li>
      ))}
    </ul>
  );
}
