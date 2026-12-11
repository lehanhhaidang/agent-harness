"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import Script from "next/script";
import { type ReactNode, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { usePendingApprovals } from "@/features/approvals";
import { useActiveConsoleDeployment } from "@/features/apps";
import { SessionGuard, SignOutButton } from "@/features/session";
import { useToolsToReview } from "@/features/tools";
import { startConsoleSession } from "@/shared/api";
import { fallbackLanguage, supportedLanguages, useLanguagePreference } from "@/shared/i18n";
import { useIsHydrated, useThemePreference } from "@/shared/theme";
import { cx, Switch } from "@/shared/ui";

declare global {
  interface Window {
    HarnessChat?: {
      init: (config: {
        appCode: string;
        siteKey?: string;
        getSession?: () => Promise<{ token: string; expiresIn: number }>;
        container?: HTMLElement;
        title?: string;
      }) => { destroy: () => void };
    };
  }
}

const NAV_ITEMS = [
  { href: "/apps", label: "nav.apps" },
  { href: "/knowledge", label: "nav.knowledge" },
  { href: "/tools", label: "nav.tools" },
  { href: "/providers", label: "nav.providers" },
  { href: "/approvals", label: "nav.approvals" },
  { href: "/audit-log", label: "nav.auditLog" },
  { href: "/members", label: "nav.members" },
] as const;

/** Frame of every signed-in page: the workspace sidebar on the left, the page on the right (spec P2-08). */
export function ConsoleShell({ children }: { children: ReactNode }) {
  return (
    <SessionGuard>
      <div className="flex min-h-screen flex-col md:flex-row">
        <Sidebar />
        <main className="mx-auto flex w-full max-w-6xl min-w-0 flex-1 flex-col gap-6 p-6">
          {children}
        </main>
      </div>
      <ConsoleWidget />
    </SessionGuard>
  );
}

function ConsoleWidget() {
  const { data } = useActiveConsoleDeployment();
  const [ready, setReady] = useState(false);
  const active = data?.deployment ?? null;
  const deploymentId = active?.id;
  const appCode = active?.code;
  const role = active?.role;

  useEffect(() => {
    if (!ready || !deploymentId || !appCode || !role || !window.HarnessChat) return;
    const widget = window.HarnessChat.init({
      appCode,
      getSession: async () => {
        const res = await startConsoleSession({ throwOnError: true });
        return { token: res.data.token, expiresIn: res.data.expires_in };
      },
    });
    return () => widget.destroy();
  }, [ready, deploymentId, appCode, role]);

  return <Script src="/embed.js" strategy="afterInteractive" onReady={() => setReady(true)} />;
}

function Sidebar() {
  const { t } = useTranslation();
  const pathname = usePathname();
  const counts: Partial<Record<string, number>> = {
    "/tools": useToolsToReview(),
    "/approvals": usePendingApprovals(),
  };
  return (
    <aside className="flex shrink-0 flex-col gap-4 border-b border-border bg-surface p-4 md:sticky md:top-0 md:h-screen md:w-56 md:border-r md:border-b-0">
      <span className="px-2 font-semibold">{t("appName")}</span>
      <nav
        aria-label={t("nav.label")}
        className="flex flex-row flex-wrap gap-1 md:flex-1 md:flex-col"
      >
        {NAV_ITEMS.map((item) => {
          const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={active ? "page" : undefined}
              className={cx(
                "flex items-center justify-between gap-2 rounded-control px-3 py-1.5 text-sm font-medium",
                active ? "bg-background text-foreground" : "text-muted hover:text-foreground",
              )}
            >
              {t(item.label)}
              <NavCount count={counts[item.href]} />
            </Link>
          );
        })}
      </nav>
      <div className="flex flex-wrap items-center gap-3 md:flex-col md:items-start">
        <LanguageSwitch />
        <ThemeSwitch />
        <SignOutButton />
      </div>
    </aside>
  );
}

/** How many things wait for an admin behind a menu item. */
function NavCount({ count }: { count: number | undefined }) {
  const { t } = useTranslation();
  if (!count) return null;
  return (
    <span
      aria-label={t("nav.waiting", { count })}
      className="min-w-5 rounded-full bg-primary px-1.5 py-0.5 text-center text-xs text-primary-foreground"
    >
      {count}
    </span>
  );
}

function LanguageSwitch() {
  const { t } = useTranslation();
  const { language, setLanguage } = useLanguagePreference();
  const hydrated = useIsHydrated();
  const activeLanguage = hydrated ? language : fallbackLanguage;

  return (
    <div
      role="group"
      aria-label={t("nav.language")}
      className="inline-flex items-center rounded-control border border-border bg-background p-0.5 text-xs font-medium"
    >
      {supportedLanguages.map((code) => {
        const active = activeLanguage === code;
        return (
          <button
            key={code}
            type="button"
            aria-pressed={active}
            onClick={() => setLanguage(code)}
            className={cx(
              "cursor-pointer rounded px-2 py-0.5 uppercase transition",
              active ? "bg-surface text-foreground shadow-xs" : "text-muted hover:text-foreground",
            )}
          >
            {code}
          </button>
        );
      })}
    </div>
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
