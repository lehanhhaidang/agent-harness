"use client";

import { useTranslation } from "react-i18next";

import type { DocumentStatus } from "@/shared/api";
import { cx } from "@/shared/ui";

/** Indexing progress of a document as a small label. */
export function DocumentStatusBadge({ status }: { status: DocumentStatus }) {
  const { t } = useTranslation();
  return (
    <span
      className={cx(
        "rounded-control px-2 py-0.5 text-xs font-medium",
        status === "ready" && "bg-background text-foreground",
        status === "error" && "bg-danger text-danger-foreground",
        status !== "ready" && status !== "error" && "border border-border text-muted",
      )}
    >
      {t(`knowledge.status.${status}`)}
    </span>
  );
}
