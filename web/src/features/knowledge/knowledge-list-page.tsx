"use client";

import { ArrowRight, Plus } from "lucide-react";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { FormError, ListCard, ListCardSkeleton, PageHeader } from "@/shared/ui";

import { ConnectExternalDialog } from "./connect-external-dialog";
import { useKnowledgeBases } from "./knowledge-queries";

/** Every knowledge base of the workspace as a divided list, with the ways to add one. */
export function KnowledgeListPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const bases = useKnowledgeBases();

  return (
    <>
      <PageHeader
        title={t("knowledge.title")}
        description={t("knowledge.pageDescription")}
        actions={
          <>
            <Link
              href="/knowledge/external"
              className="inline-flex h-9 items-center rounded-control px-2.5 text-sm font-medium text-muted transition-colors hover:bg-foreground/5 hover:text-foreground"
            >
              {t("knowledge.external.manage")}
            </Link>
            <ConnectExternalDialog />
            <Link
              href="/knowledge/create"
              className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-control bg-primary px-3.5 text-sm font-medium whitespace-nowrap text-primary-foreground transition-opacity hover:opacity-90"
            >
              <Plus size={15} aria-hidden="true" />
              {t("knowledge.create")}
            </Link>
          </>
        }
      />
      <FormError>{bases.isError ? errorText(bases.error) : null}</FormError>
      {!bases.data && !bases.isError ? (
        <ListCardSkeleton rows={3} dot={false} label={t("common.loading")} />
      ) : null}
      {bases.data?.length === 0 ? (
        <div className="flex flex-col items-center gap-2 rounded-panel border border-dashed border-border bg-surface px-4 py-10 text-center">
          <p className="text-sm font-medium">{t("knowledge.create")}</p>
          <p className="text-xs text-muted">{t("knowledge.createHint")}</p>
          <Link
            href="/knowledge/create"
            className="mt-2 inline-flex h-8 items-center gap-1.5 rounded-control bg-primary px-3 text-xs font-medium text-primary-foreground hover:opacity-90"
          >
            <Plus size={14} aria-hidden="true" />
            {t("knowledge.create")}
          </Link>
        </div>
      ) : null}
      {bases.data?.length ? (
        <ListCard>
          {bases.data.map((kb) => (
            <KnowledgeBaseRow key={kb.id} kb={kb} />
          ))}
        </ListCard>
      ) : null}
    </>
  );
}

function KnowledgeBaseRow({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  return (
    <Link
      href={`/knowledge/${kb.id}`}
      className="flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-foreground/3"
    >
      <div className="flex min-w-0 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-sm font-medium text-foreground">{kb.name}</span>
          <span className="rounded bg-foreground/6 px-1.5 py-0.5 text-[11px] text-muted">
            {t(`knowledge.searchModes.${kb.search_mode}`)}
          </span>
        </div>
        {kb.description ? (
          <span className="line-clamp-1 text-xs text-muted">{kb.description}</span>
        ) : null}
      </div>
      <div className="flex items-center gap-3 text-xs text-muted">
        {kb.external ? null : (
          <span>{t("knowledge.documentCount", { count: kb.document_count })}</span>
        )}
        {kb.role_ids.length ? null : (
          <span className="font-medium text-danger">{t("knowledge.noRoles")}</span>
        )}
        <ArrowRight size={14} aria-hidden="true" className="shrink-0" />
      </div>
    </Link>
  );
}
