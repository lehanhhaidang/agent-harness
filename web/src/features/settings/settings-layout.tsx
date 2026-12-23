"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { useCurrentAdmin } from "@/features/session";
import { ROUTES } from "@/shared/routes";
import { cx } from "@/shared/ui";

const GROUPS = [
  {
    label: "settings.groups.account",
    items: [{ href: ROUTES.settingsAccount, label: "settings.nav.account" }],
  },
  {
    label: "settings.groups.workspace",
    items: [
      { href: ROUTES.settingsGeneral, label: "settings.nav.general" },
      { href: ROUTES.providers, label: "nav.providers" },
      { href: ROUTES.members, label: "nav.members" },
      { href: ROUTES.settingsUploads, label: "settings.nav.uploads" },
      { href: ROUTES.settingsSandbox, label: "tools.tabs.sandbox" },
      { href: ROUTES.settingsUsage, label: "settings.usage.title" },
    ],
  },
] as const;

/** Only for whoever runs the server; the API answers 404 to everyone else. */
const SYSTEM_GROUP = {
  label: "settings.groups.system",
  items: [
    { href: ROUTES.systemWorkspaces, label: "system.workspaces.title" },
    { href: ROUTES.systemProviders, label: "system.providers.title" },
    { href: ROUTES.systemLimits, label: "system.limits.title" },
    { href: ROUTES.systemSignUp, label: "system.signUp.title" },
  ],
} as const;

/** Every setting that is not about one agent, knowledge base, or workflow, behind one menu (spec P6-10). */
export function SettingsLayout({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const admin = useCurrentAdmin();
  const groups = admin.is_system_admin ? [...GROUPS, SYSTEM_GROUP] : GROUPS;

  return (
    <div className="flex flex-col gap-6 md:flex-row md:gap-8">
      <aside className="flex shrink-0 flex-col gap-4 md:sticky md:top-7 md:w-44 md:self-start">
        {groups.map((group) => (
          <div key={group.label} className="flex flex-col gap-1">
            <p
              aria-hidden="true"
              className="px-3 text-[11px] font-medium tracking-wide text-muted uppercase"
            >
              {t(group.label)}
            </p>
            <nav aria-label={t(group.label)} className="flex flex-wrap gap-0.5 md:flex-col">
              {group.items.map((item) => {
                const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    aria-current={active ? "page" : undefined}
                    className={cx(
                      "rounded-control px-3 py-1.5 text-sm transition-colors duration-150 motion-reduce:transition-none",
                      active
                        ? "bg-foreground/8 font-medium text-foreground"
                        : "text-muted hover:bg-foreground/5 hover:text-foreground",
                    )}
                  >
                    {t(item.label)}
                  </Link>
                );
              })}
            </nav>
          </div>
        ))}
      </aside>
      <div
        key={pathname}
        className="flex min-w-0 flex-1 flex-col gap-6 animate-tab-in motion-reduce:animate-none"
      >
        {children}
      </div>
    </div>
  );
}
