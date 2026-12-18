"use client";

import { useTranslation } from "react-i18next";

import type { DocumentProgressResponse, DocumentStatus } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { cx } from "@/shared/ui";

const ACTIVE_STAGES: ReadonlySet<DocumentStatus> = new Set(["parsing", "chunking", "embedding"]);

/** Percentage in `[0, 100]` for a live embedding progress payload, or `null` when unavailable. */
export function embeddingProgressPercent(
  status: DocumentStatus,
  progress: DocumentProgressResponse | null | undefined,
): number | null {
  if (status !== "embedding" || !progress || progress.total <= 0) return null;
  return Math.min(100, Math.max(0, Math.round((progress.done / progress.total) * 100)));
}

/** Indexing state of a document: a status label, plus a live chunk progress bar during embedding. */
export function DocumentStatusBadge({
  status,
  progress,
}: {
  status: DocumentStatus;
  progress?: DocumentProgressResponse | null;
}) {
  const { t } = useTranslation();
  const percent = embeddingProgressPercent(status, progress);

  if (percent !== null && progress) {
    return <EmbeddingProgressBar percent={percent} progress={progress} />;
  }

  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 rounded-control px-2 py-0.5 text-xs font-medium",
        status === "ready" && "bg-background text-foreground",
        status === "error" && "bg-danger text-danger-foreground",
        status !== "ready" && status !== "error" && "border border-border text-muted",
      )}
    >
      {ACTIVE_STAGES.has(status) ? (
        <span
          aria-hidden="true"
          className="size-1.5 rounded-full bg-primary animate-pulse motion-reduce:animate-none"
        />
      ) : null}
      {t(`knowledge.status.${status}`)}
    </span>
  );
}

function EmbeddingProgressBar({
  percent,
  progress,
}: {
  percent: number;
  progress: DocumentProgressResponse;
}) {
  const { t } = useTranslation();
  const format = useFormat();

  return (
    <div className="inline-flex min-w-36 flex-col gap-1">
      <div className="flex items-center justify-between gap-2 text-xs">
        <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
          <span
            aria-hidden="true"
            className="size-1.5 rounded-full bg-primary animate-pulse motion-reduce:animate-none"
          />
          {t("knowledge.status.embedding")}
        </span>
        <span className="text-muted tabular-nums">
          {percent}% ({format.number(progress.done)}/{format.number(progress.total)})
        </span>
      </div>
      <div
        role="progressbar"
        aria-label={t("knowledge.status.embeddingProgressLabel", { percent })}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="h-1.5 w-full overflow-hidden rounded-full bg-surface"
      >
        <div
          className="h-full bg-primary transition-all motion-reduce:transition-none"
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
