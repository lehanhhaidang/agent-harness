"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DocumentResponse, type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { FormError, Panel, TableSkeleton } from "@/shared/ui";

import { formatAcceptedExtensions } from "../knowledge-constants";
import {
  useIndexingDocuments,
  useKnowledgeBase,
  useUploadDocument,
  useUploadLimits,
} from "../knowledge-queries";
import { DocumentRow } from "./document-row";

/** The base's documents with their indexing state, refreshed while any is still being indexed. */
export function DocumentsPage({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const kb = useKnowledgeBase(kbId);
  const documents = useIndexingDocuments(kbId);
  const listError = documents.error ?? kb.error;
  const isLoading = (!kb.data || !documents.data) && !documents.isError && !kb.isError;

  if (kb.data?.external) {
    return (
      <Panel title={t("knowledge.tabs.documents")}>
        <p className="text-sm text-muted">{t("knowledge.documents.external")}</p>
      </Panel>
    );
  }
  return (
    <Panel
      title={t("knowledge.tabs.documents")}
      description={t("knowledge.documents.hint")}
      actions={<UploadButton kbId={kbId} />}
    >
      <FormError>{listError ? errorText(listError) : null}</FormError>
      {isLoading ? <TableSkeleton rows={3} columns={6} label={t("common.loading")} /> : null}
      {documents.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("knowledge.documents.empty")}</p>
      ) : null}
      {documents.data?.length && kb.data ? (
        <DocumentsTable kb={kb.data} documents={documents.data} />
      ) : null}
    </Panel>
  );
}

function DocumentsTable({
  kb,
  documents,
}: {
  kb: KnowledgeBaseResponse;
  documents: DocumentResponse[];
}) {
  const { t } = useTranslation();
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-muted">
          <tr>
            <th className="w-full min-w-48 py-2 pr-3 font-medium">{t("fields.name")}</th>
            <th className="w-36 py-2 pr-3 font-medium whitespace-nowrap">
              {t("knowledge.documents.status")}
            </th>
            <th className="w-28 py-2 pr-3 font-medium whitespace-nowrap">
              {t("knowledge.documents.size")}
            </th>
            <th className="w-20 py-2 pr-3 font-medium whitespace-nowrap">
              {t("knowledge.documents.enabled")}
            </th>
            <th className="w-44 py-2 text-right font-medium whitespace-nowrap">
              <span className="sr-only">{t("common.actions")}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {documents.map((doc) => (
            <DocumentRow key={doc.id} kb={kb} doc={doc} />
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Upload more files into the base; each is queued for indexing as soon as it is stored. */
function UploadButton({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const upload = useUploadDocument(kbId);
  const limits = useUploadLimits();
  const accepted = formatAcceptedExtensions(limits.data?.allowed_extensions);
  const [failures, setFailures] = useState<string[]>([]);

  async function add(list: FileList | null) {
    const failed: string[] = [];
    for (const file of Array.from(list ?? [])) {
      try {
        await upload.mutateAsync({ path: { kb_id: kbId }, body: { file } });
      } catch (error) {
        failed.push(`${file.name}: ${errorText(error)}`);
      }
    }
    setFailures(failed);
  }

  return (
    <div className="flex flex-col items-end gap-1">
      <label className="inline-flex min-w-28 cursor-pointer items-center justify-center rounded-control bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground focus-within:outline-2 focus-within:outline-focus hover:opacity-90">
        {upload.isPending ? t("knowledge.wizard.uploading") : t("knowledge.documents.upload")}
        <input
          type="file"
          multiple
          className="sr-only"
          accept={accepted}
          onChange={(event) => {
            void add(event.target.files);
            event.target.value = "";
          }}
        />
      </label>
      <FormError>{failures.length ? failures.join("\n") : null}</FormError>
    </div>
  );
}
