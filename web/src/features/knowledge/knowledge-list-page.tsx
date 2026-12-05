"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { FormError, PageHeader, Skeleton } from "@/shared/ui";

import { ConnectExternalDialog } from "./connect-external-dialog";
import { useKnowledgeBases } from "./knowledge-queries";

const CARD = "flex flex-col gap-2 rounded-panel border border-border bg-surface p-5";

/** Every knowledge base of the workspace as cards, with the ways to add one. */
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
              className="text-sm font-medium text-primary hover:underline"
            >
              {t("knowledge.external.manage")}
            </Link>
            <ConnectExternalDialog />
          </>
        }
      />
      <FormError>{bases.isError ? errorText(bases.error) : null}</FormError>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        <Link href="/knowledge/create" className={`${CARD} border-dashed hover:border-primary`}>
          <span className="font-semibold">{t("knowledge.create")}</span>
          <span className="text-sm text-muted">{t("knowledge.createHint")}</span>
        </Link>
        {!bases.data && !bases.isError ? <KnowledgeCardSkeletons /> : null}
        {bases.data?.map((kb) => (
          <KnowledgeBaseCard key={kb.id} kb={kb} />
        ))}
      </div>
    </>
  );
}

function KnowledgeCardSkeletons() {
  const { t } = useTranslation();
  return [0, 1].map((index) => (
    <div
      key={index}
      role={index === 0 ? "status" : undefined}
      aria-label={index === 0 ? t("common.loading") : undefined}
      className={CARD}
    >
      <Skeleton className="h-5 w-36" />
      <Skeleton className="h-4 w-full" />
      <Skeleton className="mt-2 h-3.5 w-28" />
    </div>
  ));
}

function KnowledgeBaseCard({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  return (
    <Link href={`/knowledge/${kb.id}`} className={`${CARD} hover:border-primary`}>
      <span className="font-semibold">{kb.name}</span>
      {kb.description ? (
        <span className="line-clamp-2 text-sm text-muted">{kb.description}</span>
      ) : null}
      <span className="mt-auto flex flex-wrap gap-2 text-xs text-muted">
        <span>{t(`knowledge.searchModes.${kb.search_mode}`)}</span>
        {kb.external ? null : (
          <span>· {t("knowledge.documentCount", { count: kb.document_count })}</span>
        )}
        {kb.role_ids.length ? null : (
          <span className="text-danger">· {t("knowledge.noRoles")}</span>
        )}
      </span>
    </Link>
  );
}
