"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { FormError, Panel, SkeletonLines } from "@/shared/ui";

import { useIndexingDocuments } from "../knowledge-queries";
import { DocumentStatusBadge } from "../document-status-badge";

/** Step 3: the new base's documents, refreshed until every one is ready or failed. */
export function ProcessStep({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const documents = useIndexingDocuments(kbId);
  const done =
    documents.data?.filter((d) => d.status === "ready" || d.status === "error").length ?? 0;

  return (
    <Panel
      title={t("knowledge.wizard.processTitle")}
      description={t("knowledge.wizard.processHint", { done, total: documents.data?.length ?? 0 })}
      actions={
        <Link
          href={`/knowledge/${kbId}`}
          className="text-sm font-medium text-primary hover:underline"
        >
          {t("knowledge.wizard.open")}
        </Link>
      }
    >
      <FormError>{documents.isError ? errorText(documents.error) : null}</FormError>
      {!documents.data && !documents.isError ? (
        <SkeletonLines rows={3} label={t("common.loading")} />
      ) : null}
      {documents.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("knowledge.wizard.noDocuments")}</p>
      ) : null}
      <ul className="flex flex-col divide-y divide-border text-sm">
        {documents.data?.map((doc) => (
          <li key={doc.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span className="truncate">{doc.name}</span>
            <span className="flex items-center gap-3">
              {doc.error ? <span className="text-danger">{doc.error}</span> : null}
              <DocumentStatusBadge status={doc.status} progress={doc.progress} />
            </span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}
