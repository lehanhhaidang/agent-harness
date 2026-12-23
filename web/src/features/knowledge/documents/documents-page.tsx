"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DocumentResponse, type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { Checkbox, FormError, Panel, TableSkeleton } from "@/shared/ui";

import { KnowledgeConfigStrip } from "../knowledge-config-strip";
import { useIndexingDocuments, useKnowledgeBase } from "../knowledge-queries";
import { DocumentPropertiesDialog } from "../properties/document-properties-dialog";
import { DocumentRow } from "./document-row";
import { UploadDocumentsDialog } from "./upload-documents-dialog";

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
      actions={kb.data ? <UploadDocumentsDialog kb={kb.data} /> : null}
    >
      <FormError>{listError ? errorText(listError) : null}</FormError>
      {kb.data ? <KnowledgeConfigStrip kb={kb.data} /> : null}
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
  const [chosen, setChosen] = useState<ReadonlySet<string>>(new Set());
  const selectable = kb.property_fields.length > 0;
  // A document deleted meanwhile is no longer in the list, so it drops out of the selection.
  const selected = documents.filter((doc) => chosen.has(doc.id));

  function select(ids: readonly string[], checked: boolean) {
    const next = new Set(chosen);
    for (const id of ids) {
      if (checked) next.add(id);
      else next.delete(id);
    }
    setChosen(next);
  }

  return (
    <div className="flex flex-col gap-3">
      {selected.length > 1 ? (
        <div>
          <DocumentPropertiesDialog
            kb={kb}
            documents={selected}
            onSaved={() => setChosen(new Set())}
          />
        </div>
      ) : null}
      <div className="overflow-x-scroll">
        <table className="w-full text-left text-sm">
          <thead className="text-muted">
            <tr>
              {selectable ? (
                <th className="py-2 pr-3">
                  <Checkbox
                    aria-label={t("knowledge.properties.selectAll")}
                    checked={selected.length === documents.length}
                    indeterminate={selected.length > 0 && selected.length < documents.length}
                    onCheckedChange={(checked) =>
                      select(
                        documents.map((doc) => doc.id),
                        checked,
                      )
                    }
                  />
                </th>
              ) : null}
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
              <DocumentRow
                key={doc.id}
                kb={kb}
                doc={doc}
                selection={
                  selectable
                    ? {
                        checked: chosen.has(doc.id),
                        onChange: (checked) => select([doc.id], checked),
                      }
                    : undefined
                }
              />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
