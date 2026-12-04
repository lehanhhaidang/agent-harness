"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { SessionGuard, SignOutButton } from "@/features/session";
import { cx } from "@/shared/ui";

const NAV_ITEMS = [
  { href: "/apps", label: "nav.apps" },
  { href: "/knowledge", label: "nav.knowledge" },
  { href: "/providers", label: "nav.providers" },
  { href: "/members", label: "nav.members" },
] as const;

/** Frame of every signed-in page: navigation on top, the page below. */
export function ConsoleShell({ children }: { children: ReactNode }) {
  return (
    <SessionGuard>
      <div className="flex min-h-screen flex-col">
        <TopBar />
        <main className="mx-auto flex w-full max-w-5xl flex-col gap-6 p-6">{children}</main>
      </div>
    </SessionGuard>
  );
}

function TopBar() {
  const { t } = useTranslation();
  const pathname = usePathname();
  return (
    <header className="border-b border-border bg-surface">
      <div className="mx-auto flex w-full max-w-5xl flex-wrap items-center gap-6 px-6 py-3">
        <span className="font-semibold">{t("appName")}</span>
        <nav aria-label={t("nav.label")} className="flex flex-1 flex-wrap gap-1">
          {NAV_ITEMS.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "rounded-control px-3 py-1.5 text-sm",
                  active ? "bg-background font-medium" : "text-muted hover:text-foreground",
                )}
              >
                {t(item.label)}
              </Link>
            );
          })}
        </nav>
        <SignOutButton />
      </div>
    </header>
  );
}
