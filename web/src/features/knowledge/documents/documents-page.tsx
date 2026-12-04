"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { FormError, Panel } from "@/shared/ui";

import { useIndexingDocuments, useKnowledgeBase, useUploadDocument } from "../knowledge-queries";
import { DocumentRow } from "./document-row";

/** The base's documents with their indexing state, refreshed while any is still being indexed. */
export function DocumentsPage({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const kb = useKnowledgeBase(kbId);
  const documents = useIndexingDocuments(kbId);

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
      <FormError>{documents.isError ? errorText(documents.error) : null}</FormError>
      {documents.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("knowledge.documents.empty")}</p>
      ) : null}
      {documents.data?.length && kb.data ? (
        <table className="w-full text-left text-sm">
          <thead className="text-muted">
            <tr>
              <th className="py-2 font-medium">{t("fields.name")}</th>
              <th className="py-2 font-medium">{t("knowledge.documents.status")}</th>
              <th className="py-2 font-medium">{t("knowledge.documents.size")}</th>
              <th className="py-2 font-medium">{t("knowledge.documents.access")}</th>
              <th className="py-2 font-medium">{t("knowledge.documents.enabled")}</th>
              <th className="py-2 font-medium">
                <span className="sr-only">{t("common.actions")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {documents.data.map((doc) => (
              <DocumentRow key={doc.id} kb={kb.data} doc={doc} />
            ))}
          </tbody>
        </table>
      ) : null}
    </Panel>
  );
}

/** Upload more files into the base; each is queued for indexing as soon as it is stored. */
function UploadButton({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const upload = useUploadDocument(kbId);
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
      <label className="cursor-pointer rounded-control bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground focus-within:outline-2 focus-within:outline-focus hover:opacity-90">
        {upload.isPending ? t("knowledge.wizard.uploading") : t("knowledge.documents.upload")}
        <input
          type="file"
          multiple
          className="sr-only"
          accept=".pdf,.docx,.xlsx,.csv,.txt,.md,.html"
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
