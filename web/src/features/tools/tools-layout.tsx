"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { cx, PageHeader } from "@/shared/ui";

import { useToolsToReview } from "./tool-queries";

const TABS = [
  { href: "/tools", label: "tools.tabs.builtIn" },
  { href: "/tools/mcp", label: "tools.tabs.mcp" },
  { href: "/tools/apis", label: "tools.tabs.apis" },
  { href: "/tools/apps", label: "tools.tabs.apps" },
  { href: "/tools/sandbox", label: "tools.tabs.sandbox" },
] as const;

/** Frame of the workspace's Tools pages: one tab per source, each with its own address (spec P3-09). */
export function ToolsLayout({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const waiting = useToolsToReview();
  return (
    <>
      <PageHeader title={t("tools.title")} description={t("tools.description")} />
      <nav
        aria-label={t("tools.tabs.label")}
        className="flex flex-wrap gap-1 border-b border-border"
      >
        {TABS.map((tab) => {
          const active =
            tab.href === "/tools" ? pathname === tab.href : pathname.startsWith(tab.href);
          return (
            <Link
              key={tab.href}
              href={tab.href}
              aria-current={active ? "page" : undefined}
              className={cx(
                "-mb-px border-b-2 px-3 py-2 text-sm font-medium",
                active
                  ? "border-primary text-foreground"
                  : "border-transparent text-muted hover:text-foreground",
              )}
            >
              {t(tab.label)}
              {tab.href === "/tools/mcp" && waiting ? ` (${waiting})` : null}
            </Link>
          );
        })}
      </nav>
      {children}
    </>
  );
}
