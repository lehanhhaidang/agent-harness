"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/shared/ui";

import { DocumentStatusBadge, embeddingProgressPercent } from "./document-status-badge";
import { ACTIVE_DOCUMENT_STATUSES, FINISHED_DOCUMENT_STATUSES } from "./knowledge-constants";
import { useCancelDocument, useIndexingDocuments } from "./knowledge-queries";

const FINISHED = FINISHED_DOCUMENT_STATUSES;

/**
 * Live indexing tracker rendered directly inside the `Embedding` (or `Chunking`) card after a
 * re-index change, with an option to collapse it and let indexing continue in the background.
 */
export function InlineIndexingBanner({
  kbId,
  active,
  onDismiss,
}: {
  kbId: string;
  /** True right after the admin confirmed a re-index on this card. */
  active: boolean;
  onDismiss: () => void;
}) {
  const { t } = useTranslation();
  const documents = useIndexingDocuments(kbId);
  const cancel = useCancelDocument(kbId);
  const [minimized, setMinimized] = useState(false);
  const list = documents.data ?? [];
  const total = list.length;
  const done = list.filter((doc) => FINISHED.has(doc.status)).length;
  const errors = list.filter((doc) => doc.status === "error").length;
  const inProgress = total > 0 && done < total;

  if (!active && !inProgress) return null;
  if (total === 0) return null;

  if (minimized && inProgress) {
    return (
      <div
        role="status"
        aria-live="polite"
        className="flex flex-wrap items-center justify-between gap-3 rounded-control border border-border bg-background/70 px-3.5 py-2 text-xs"
      >
        <span className="text-muted tabular-nums">
          {t("knowledge.indexingBanner.running", { done, total })}
        </span>
        <button
          type="button"
          onClick={() => setMinimized(false)}
          className="cursor-pointer font-medium text-primary hover:underline"
        >
          {t("knowledge.indexingBanner.showProgress")}
        </button>
      </div>
    );
  }

  if (minimized && !inProgress) return null;

  const completedUnits = list.reduce((sum, doc) => {
    if (FINISHED.has(doc.status)) return sum + 1;
    const docPercent = embeddingProgressPercent(doc.status, doc.progress);
    return sum + (docPercent !== null ? docPercent / 100 : 0);
  }, 0);
  const percent = Math.round((completedUnits / total) * 100);
  const summary = inProgress
    ? t("knowledge.indexingBanner.running", { done, total })
    : errors > 0
      ? t("knowledge.indexingBanner.finishedWithErrors", { count: errors })
      : t("knowledge.indexingBanner.finished", { total });

  return (
    <div
      role="status"
      aria-live="polite"
      className="flex flex-col gap-3 rounded-control border border-border bg-background/70 p-3.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="text-xs font-medium tabular-nums">{summary}</span>
        <div className="flex items-center gap-2">
          {inProgress ? (
            <Button
              variant="secondary"
              className="h-7 px-2.5 text-xs"
              onClick={() => setMinimized(true)}
            >
              {t("knowledge.indexingBanner.hideBackground")}
            </Button>
          ) : (
            <>
              <Link
                href={`/knowledge/${kbId}`}
                className="text-xs font-medium text-primary hover:underline"
              >
                {t("knowledge.indexingBanner.viewDocuments")}
              </Link>
              <Button variant="secondary" className="h-7 px-2.5 text-xs" onClick={onDismiss}>
                {t("knowledge.indexingBanner.dismiss")}
              </Button>
            </>
          )}
        </div>
      </div>
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface">
        <div
          className="h-full bg-primary transition-all motion-reduce:transition-none"
          style={{ width: `${percent}%` }}
        />
      </div>
      <ul className="flex max-h-36 flex-col divide-y divide-border overflow-y-auto text-xs">
        {list.map((doc) => (
          <li key={doc.id} className="flex items-center justify-between gap-3 py-1.5">
            <span className="min-w-0 truncate">{doc.name}</span>
            <span className="flex shrink-0 items-center gap-2">
              {doc.error ? (
                <span className="max-w-60 truncate text-danger">{doc.error}</span>
              ) : null}
              <DocumentStatusBadge status={doc.status} progress={doc.progress} />
              {ACTIVE_DOCUMENT_STATUSES.has(doc.status) ? (
                <Button
                  variant="danger"
                  className="h-6 px-2 text-xs"
                  disabled={cancel.isPending}
                  onClick={() => cancel.mutate({ path: { kb_id: kbId, doc_id: doc.id } })}
                >
                  {t("knowledge.documents.stop")}
                </Button>
              ) : null}
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
