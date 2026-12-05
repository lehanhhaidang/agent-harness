"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { SessionGuard, SignOutButton } from "@/features/session";
import { useIsHydrated, useThemePreference } from "@/shared/theme";
import { cx, Switch } from "@/shared/ui";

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
                  "rounded-control px-3 py-1.5 text-sm font-medium",
                  active ? "bg-background text-foreground" : "text-muted hover:text-foreground",
                )}
              >
                {t(item.label)}
              </Link>
            );
          })}
        </nav>
        <div className="flex shrink-0 items-center gap-3">
          <ThemeSwitch />
          <SignOutButton />
        </div>
      </div>
    </header>
  );
}

function ThemeSwitch() {
  const { t } = useTranslation();
  const { resolvedTheme, setPreference } = useThemePreference();
  const hydrated = useIsHydrated();
  const isDark = hydrated ? resolvedTheme === "dark" : true;

  return (
    <label className="inline-flex shrink-0 cursor-pointer items-center gap-2 text-sm text-muted select-none hover:text-foreground">
      <MoonIcon />
      <Switch
        aria-label={t("theme.darkMode")}
        checked={isDark}
        onCheckedChange={(checked) => setPreference(checked ? "dark" : "light")}
      />
    </label>
  );
}

function MoonIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
      <path
        d="M13.2 9.8A5.5 5.5 0 0 1 6.2 2.8a5.5 5.5 0 1 0 7 7Z"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
