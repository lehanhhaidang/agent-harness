"use client";

import { Settings2 } from "lucide-react";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import type { KnowledgeBaseResponse } from "@/shared/api";
import { ROUTES } from "@/shared/routes";

import { formatChunkingSummary, formatEmbeddingChoice } from "./knowledge-settings-compare";

/** Structured 3-column summary of a knowledge base's active indexing settings. */
export function KnowledgeConfigStrip({
  kb,
  showEdit = true,
}: {
  kb: KnowledgeBaseResponse;
  showEdit?: boolean;
}) {
  const { t } = useTranslation();
  const readerLabel = t(`knowledge.readers.${kb.reader ?? "builtin"}`);
  const chunkingLabel = formatChunkingSummary(kb.chunking, {
    general: t("knowledge.modeGeneral"),
    parentChild: t("knowledge.modeParentChild"),
    fullDoc: t("knowledge.parentFullDocument"),
  });
  const embeddingLabel = formatEmbeddingChoice(kb.embedding, t("knowledge.noEmbedding"));

  return (
    <div className="overflow-hidden rounded-control border border-border bg-background/50">
      <div className="flex items-center justify-between gap-3 border-b border-border/70 bg-background/80 px-3.5 py-2">
        <span className="text-xs font-medium text-muted">{t("knowledge.configStrip.title")}</span>
        {showEdit ? (
          <Link
            href={ROUTES.knowledgeSettings(kb.id)}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-control border border-border bg-surface px-2.5 py-1 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:bg-primary/5 hover:text-primary"
          >
            <Settings2 size={13} aria-hidden="true" />
            {t("knowledge.configStrip.editSettings")}
          </Link>
        ) : null}
      </div>
      <dl className="grid grid-cols-1 divide-y divide-border/70 sm:grid-cols-3 sm:divide-x sm:divide-y-0">
        <ConfigCell label={t("knowledge.configStrip.reader")} value={readerLabel} />
        <ConfigCell label={t("knowledge.configStrip.chunking")} value={chunkingLabel} />
        <ConfigCell label={t("knowledge.configStrip.embedding")} value={embeddingLabel} />
      </dl>
    </div>
  );
}

function ConfigCell({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0 px-3.5 py-2.5">
      <dt className="text-[11px] font-medium text-muted">{label}</dt>
      <dd title={value} className="mt-0.5 truncate text-sm font-medium text-foreground">
        {value}
      </dd>
    </div>
  );
}
