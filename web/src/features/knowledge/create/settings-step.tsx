"use client";

import { type FormEvent, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import type { KnowledgeBaseBody, PendingFileResponse } from "@/shared/api";
import { Button, FormError, Panel } from "@/shared/ui";

import {
  type ChunkMode,
  ChunkingFields,
  NameFields,
  readKnowledgeSettings,
} from "../knowledge-settings-fields";
import { useNewBaseEmbedding } from "../knowledge-queries";
import { ChunkPreviewPanel } from "./chunk-preview-panel";
import { EmbeddingFields, ReaderFields } from "../source-fields";

/** Step 2: the base's settings, with a preview of how an uploaded file would be cut. */
export function SettingsStep({
  files,
  pending,
  error,
  onBack,
  onSubmit,
}: {
  files: PendingFileResponse[];
  pending: boolean;
  error: string | null;
  onBack: () => void;
  onSubmit: (settings: KnowledgeBaseBody) => void;
}) {
  const { t } = useTranslation();
  const form = useRef<HTMLFormElement>(null);
  const [mode, setMode] = useState<ChunkMode>("general");
  const { ready, embedding } = useNewBaseEmbedding();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmit(readKnowledgeSettings(new FormData(event.currentTarget), mode));
  }

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <form ref={form} onSubmit={submit} className="flex flex-col gap-6">
        <Panel title={t("knowledge.general")}>
          <NameFields />
        </Panel>
        <Panel title={t("knowledge.chunking")} description={t("knowledge.chunkingHint")}>
          <ChunkingFields mode={mode} onModeChange={setMode} />
          <ReaderFields />
        </Panel>
        <Panel title={t("knowledge.embedding")}>
          <EmbeddingFields provider={embedding.provider} model={embedding.model} />
        </Panel>
        <FormError>{error}</FormError>
        <div className="flex justify-between">
          <Button variant="secondary" onClick={onBack} disabled={pending}>
            {t("knowledge.wizard.back")}
          </Button>
          <Button type="submit" disabled={pending || !ready}>
            {files.length ? t("knowledge.wizard.createAndIndex") : t("knowledge.wizard.create")}
          </Button>
        </div>
      </form>
      <ChunkPreviewPanel
        files={files}
        mode={mode}
        readForm={() => (form.current ? new FormData(form.current) : null)}
      />
    </div>
  );
}
