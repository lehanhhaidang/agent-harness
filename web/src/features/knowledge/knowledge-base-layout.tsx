"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Breadcrumbs, type BreadcrumbItem, PageHeader, RouteTabs, Skeleton } from "@/shared/ui";

import { useDocument, useKnowledgeBase } from "./knowledge-queries";

/** A knowledge base's name and its sections (documents, test, settings) above the current section. */
export function KnowledgeBaseLayout({ kbId, children }: { kbId: string; children: ReactNode }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const kb = useKnowledgeBase(kbId);
  const kbLabel = kb.data ? kb.data.name : <Skeleton className="h-4 w-28" />;

  return (
    <>
      <KnowledgeBreadcrumbs kbId={kbId} kbLabel={kbLabel} />
      <PageHeader
        title={kb.data ? kb.data.name : <Skeleton className="h-8 w-52" />}
        description={
          kb.data ? (
            t(`knowledge.searchModes.${kb.data.search_mode}`)
          ) : (
            <Skeleton className="mt-0.5 h-4 w-28" />
          )
        }
      />
      <KnowledgeBaseTabs kbId={kbId} />
      <div key={pathname} className="flex flex-col gap-6 animate-tab-in motion-reduce:animate-none">
        {children}
      </div>
    </>
  );
}

function KnowledgeBreadcrumbs({ kbId, kbLabel }: { kbId: string; kbLabel: ReactNode }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const base = `/knowledge/${kbId}`;
  const docId = pathname.match(/^\/knowledge\/[^/]+\/documents\/([^/]+)/)?.[1];
  const items: BreadcrumbItem[] = [{ label: t("nav.knowledge"), href: "/knowledge" }];

  if (docId) {
    items.push(
      { label: kbLabel, href: base },
      { label: t("knowledge.tabs.documents"), href: base },
      { label: <DocumentCrumbLabel kbId={kbId} docId={docId} /> },
    );
  } else if (pathname.startsWith(`${base}/test`)) {
    items.push({ label: kbLabel, href: base }, { label: t("knowledge.tabs.test") });
  } else if (pathname.startsWith(`${base}/settings`)) {
    items.push({ label: kbLabel, href: base }, { label: t("knowledge.tabs.settings") });
  } else {
    items.push({ label: kbLabel });
  }

  return (
    <Breadcrumbs
      ariaLabel={t("nav.breadcrumb")}
      backHref={docId ? base : "/knowledge"}
      backLabel={docId ? t("knowledge.segments.back") : t("knowledge.backToList")}
      items={items}
    />
  );
}

function DocumentCrumbLabel({ kbId, docId }: { kbId: string; docId: string }) {
  const doc = useDocument(kbId, docId);
  return doc.data ? doc.data.name : <Skeleton className="h-4 w-28" />;
}

function KnowledgeBaseTabs({ kbId }: { kbId: string }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const base = `/knowledge/${kbId}`;
  const tabs = [
    {
      href: base,
      label: t("knowledge.tabs.documents"),
      active: pathname === base || pathname.startsWith(`${base}/documents`),
    },
    {
      href: `${base}/test`,
      label: t("knowledge.tabs.test"),
      active: pathname.startsWith(`${base}/test`),
    },
    {
      href: `${base}/settings`,
      label: t("knowledge.tabs.settings"),
      active: pathname.startsWith(`${base}/settings`),
    },
  ];

  return <RouteTabs ariaLabel={t("knowledge.tabs.label")} items={tabs} />;
}
