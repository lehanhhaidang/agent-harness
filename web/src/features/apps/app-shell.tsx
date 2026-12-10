"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { type AppResponse, useApiErrorText } from "@/shared/api";
import { Breadcrumbs, cx, FormError, PageHeader, PanelSkeleton, Skeleton } from "@/shared/ui";

import { useApp } from "./app-queries";
import { ReadinessBadge, useRefreshReadinessOnChange } from "./app-readiness";

const APP_NAV = [
  { segment: "", label: "appNav.overview" },
  { segment: "roles", label: "appNav.roles" },
  { segment: "model", label: "appNav.model" },
  { segment: "knowledge", label: "appNav.knowledge" },
  { segment: "tools", label: "appNav.tools" },
  { segment: "deployments", label: "appNav.deployments" },
  { segment: "usage", label: "appNav.usage" },
  { segment: "settings", label: "appNav.settings" },
] as const;

/** Frame of every page inside an app: its name and readiness badge, and the app's own navigation (spec P2-08). */
export function AppShell({ appId, children }: { appId: string; children: ReactNode }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const app = useApp(appId);
  const pathname = usePathname();
  useRefreshReadinessOnChange(appId);
  const base = `/apps/${appId}`;

  return (
    <div className="flex flex-col gap-4">
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref="/apps"
        backLabel={t("apps.back")}
        items={[
          { label: t("nav.apps"), href: "/apps" },
          { label: app.data ? app.data.name : <Skeleton className="h-4 w-28" /> },
        ]}
      />
      <PageHeader
        title={app.data ? app.data.name : <Skeleton className="h-7 w-48" />}
        actions={<ReadinessBadge appId={appId} />}
      />
      <FormError>{app.isError ? errorText(app.error) : null}</FormError>
      {/* A column only on wide screens: next to the workspace sidebar it would leave too little room for tables
          and cards, so narrower screens get a row above the page. */}
      <div className="flex flex-col gap-6 xl:flex-row">
        <nav
          aria-label={t("appNav.label")}
          className="flex shrink-0 flex-row flex-wrap gap-1 border-b border-border pb-2 xl:w-44 xl:flex-col xl:border-b-0 xl:pb-0"
        >
          {APP_NAV.map((item) => {
            const href = item.segment ? `${base}/${item.segment}` : base;
            const active = item.segment ? pathname.startsWith(href) : pathname === base;
            return (
              <Link
                key={item.label}
                href={href}
                aria-current={active ? "page" : undefined}
                className={cx(
                  "rounded-control px-3 py-1.5 text-sm font-medium",
                  active
                    ? "bg-surface text-foreground shadow-xs"
                    : "text-muted hover:text-foreground",
                )}
              >
                {t(item.label)}
              </Link>
            );
          })}
        </nav>
        <div className="flex min-w-0 flex-1 flex-col gap-6">{children}</div>
      </div>
    </div>
  );
}

/** Renders `children` with the loaded app, or a skeleton while it loads. */
export function WithApp({
  appId,
  children,
}: {
  appId: string;
  children: (app: AppResponse) => ReactNode;
}) {
  const { t } = useTranslation();
  const app = useApp(appId);
  if (!app.data) {
    return app.isError ? null : (
      <div role="status" aria-label={t("common.loading")}>
        <PanelSkeleton lines={3} />
      </div>
    );
  }
  return <>{children(app.data)}</>;
}
