"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { cx, PageHeader } from "@/shared/ui";

import { useKnowledgeBase } from "./knowledge-queries";

/** A knowledge base's name and its sections (documents, settings) above the current section. */
export function KnowledgeBaseLayout({ kbId, children }: { kbId: string; children: ReactNode }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const kb = useKnowledgeBase(kbId);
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

  return (
    <>
      <PageHeader
        title={kb.data?.name ?? t("common.loading")}
        description={kb.data ? t(`knowledge.searchModes.${kb.data.search_mode}`) : undefined}
        actions={
          <Link href="/knowledge" className="text-sm font-medium text-primary hover:underline">
            {t("knowledge.backToList")}
          </Link>
        }
      />
      <nav aria-label={t("knowledge.tabs.label")} className="flex gap-1 border-b border-border">
        {tabs.map((tab) => (
          <Link
            key={tab.href}
            href={tab.href}
            aria-current={tab.active ? "page" : undefined}
            className={cx(
              "-mb-px border-b-2 px-3 py-2 text-sm",
              tab.active
                ? "border-primary font-medium"
                : "border-transparent text-muted hover:text-foreground",
            )}
          >
            {tab.label}
          </Link>
        ))}
      </nav>
      {children}
    </>
  );
}
