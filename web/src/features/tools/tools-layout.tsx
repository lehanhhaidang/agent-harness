"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { PageHeader, RouteTabs } from "@/shared/ui";

import { useToolsToReview } from "./tool-queries";

const TABS = [
  { href: "/tools", label: "tools.tabs.builtIn" },
  { href: "/tools/mcp", label: "tools.tabs.mcp" },
  { href: "/tools/apis", label: "tools.tabs.apis" },
  { href: "/tools/agents", label: "tools.tabs.apps" },
  { href: "/tools/workflows", label: "tools.tabs.workflows" },
] as const;

/** Frame of the workspace's Tools pages: one tab per source, each with its own address (spec P3-09). */
export function ToolsLayout({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const waiting = useToolsToReview();
  const items = TABS.map((tab) => ({
    href: tab.href,
    active: tab.href === "/tools" ? pathname === tab.href : pathname.startsWith(tab.href),
    label: `${t(tab.label)}${tab.href === "/tools/mcp" && waiting ? ` (${waiting})` : ""}`,
  }));

  return (
    <>
      <PageHeader title={t("tools.title")} description={t("tools.description")} />
      <RouteTabs ariaLabel={t("tools.tabs.label")} items={items} />
      <div key={pathname} className="flex flex-col gap-6 animate-tab-in motion-reduce:animate-none">
        {children}
      </div>
    </>
  );
}
