"use client";

import { Menu } from "@base-ui/react/menu";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  ArrowRight,
  BarChart3,
  BookOpen,
  Check,
  ChevronsUpDown,
  Cpu,
  Globe,
  Settings,
  Sparkles,
  Wrench,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type MouseEvent, type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type AppResponse,
  listAppDeploymentsOptions,
  listRolesOptions,
  useApiErrorText,
} from "@/shared/api";
import {
  Breadcrumbs,
  type BreadcrumbItem,
  cx,
  FormError,
  ListCardSkeleton,
  Skeleton,
} from "@/shared/ui";

import { useApp, useApps } from "./app-queries";
import { ReadinessBadge, ReadinessDot, useRefreshReadinessOnChange } from "./app-readiness";

/** Sections of an app, grouped like Vercel's project sidebar: what you build, then what you ship. */
const APP_NAV_GROUPS = [
  {
    label: "appNav.build",
    items: [
      { segment: "", label: "appNav.overview", icon: Activity },
      { segment: "roles", label: "appNav.roles", icon: Sparkles },
      { segment: "model", label: "appNav.model", icon: Cpu },
      { segment: "knowledge", label: "appNav.knowledge", icon: BookOpen },
      { segment: "tools", label: "appNav.tools", icon: Wrench },
    ],
  },
  {
    label: "appNav.ship",
    items: [
      { segment: "deployments", label: "appNav.deployments", icon: Globe },
      { segment: "usage", label: "appNav.usage", icon: BarChart3 },
      { segment: "settings", label: "appNav.settings", icon: Settings },
    ],
  },
] as const;
const APP_NAV = [...APP_NAV_GROUPS[0].items, ...APP_NAV_GROUPS[1].items] as const;

/** Top-level section of the current app path, e.g. `roles` for `/agents/1/roles/2`. */
function sectionOf(pathname: string, base: string): string {
  if (!pathname.startsWith(`${base}/`)) return "";
  return pathname.slice(base.length + 1).split("/")[0] ?? "";
}

function isPlainLeftClick(event: MouseEvent<HTMLAnchorElement>): boolean {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

/** Frame of every page inside an app: flush section panel on the left, one top bar + canvas on the right. */
export function AppShell({ appId, children }: { appId: string; children: ReactNode }) {
  const errorText = useApiErrorText();
  const app = useApp(appId);
  const pathname = usePathname();
  useRefreshReadinessOnChange(appId);
  const base = `/agents/${appId}`;
  const widthClass = sectionOf(pathname, base) === "roles" ? "max-w-6xl" : "max-w-5xl";

  return (
    <div className="flex min-h-screen flex-1 flex-col md:flex-row">
      <aside className="flex shrink-0 flex-col gap-4 border-b border-border bg-background px-2.5 py-2.5 md:sticky md:top-0 md:h-screen md:w-[212px] md:overflow-y-auto md:border-r md:border-b-0">
        <AppSwitcher appId={appId} appName={app.data?.name} />
        <AppNav base={base} />
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopBar
          appId={appId}
          appLabel={app.data ? app.data.name : <Skeleton className="h-4 w-24" />}
          widthClass={widthClass}
        />
        <div
          key={pathname}
          className={cx(
            "mx-auto flex w-full min-w-0 flex-1 flex-col gap-6 px-6 py-7 animate-tab-in motion-reduce:animate-none md:px-8",
            widthClass,
          )}
        >
          <FormError>{app.isError ? errorText(app.error) : null}</FormError>
          {children}
        </div>
      </div>
    </div>
  );
}

/** Grouped section links; the clicked link highlights at once, before the route finishes loading. */
function AppNav({ base }: { base: string }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const [pending, setPending] = useState<{ from: string; to: string } | null>(null);
  const current = sectionOf(pathname, base);
  const visual = pending && pending.from === pathname ? pending.to : current;

  return (
    <nav aria-label={t("appNav.label")} className="flex flex-col gap-4">
      {APP_NAV_GROUPS.map((group) => (
        <div key={group.label} className="flex flex-col gap-0.5">
          <span className="px-2.5 pb-1 text-[10px] font-semibold tracking-wider text-muted/70 uppercase">
            {t(group.label)}
          </span>
          {group.items.map((item) => {
            const Icon = item.icon;
            const href = item.segment ? `${base}/${item.segment}` : base;
            const active = visual === item.segment;
            return (
              <Link
                key={item.segment}
                href={href}
                aria-current={current === item.segment ? "page" : undefined}
                onClick={(event) => {
                  if (item.segment !== current && isPlainLeftClick(event)) {
                    setPending({ from: pathname, to: item.segment });
                  }
                }}
                className={cx(
                  "flex h-9 items-center gap-2.5 rounded-control px-2.5 text-sm",
                  "transition-colors duration-150 motion-reduce:transition-none",
                  active
                    ? "bg-foreground/8 font-medium text-foreground"
                    : "text-muted hover:bg-foreground/5 hover:text-foreground",
                )}
              >
                <Icon size={15} aria-hidden="true" className="shrink-0" />
                <span className="truncate">{t(item.label)}</span>
              </Link>
            );
          })}
        </div>
      ))}
    </nav>
  );
}

/** Current app name with a menu to jump to the same section of another app. */
function AppSwitcher({ appId, appName }: { appId: string; appName: string | undefined }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const apps = useApps();
  const section = sectionOf(pathname, `/agents/${appId}`);

  return (
    <Menu.Root>
      <Menu.Trigger
        aria-label={t("appNav.switchApp")}
        className="flex h-9 w-full cursor-pointer items-center justify-between gap-2 rounded-control px-2.5 text-left transition-colors hover:bg-foreground/5 data-popup-open:bg-foreground/5 motion-reduce:transition-none"
      >
        <span className="flex min-w-0 items-center gap-2">
          <ReadinessDot appId={appId} />
          <span className="truncate text-sm font-semibold">
            {appName ?? <Skeleton className="h-4 w-28" />}
          </span>
        </span>
        <ChevronsUpDown size={14} aria-hidden="true" className="shrink-0 text-muted" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Positioner align="start" sideOffset={4} className="z-50">
          <Menu.Popup
            className={cx(
              "w-(--anchor-width) min-w-52 rounded-control border border-border bg-surface p-1 shadow-md outline-hidden",
              "origin-(--transform-origin) transition-[transform,scale,opacity] duration-120 ease-out",
              "data-starting-style:scale-95 data-starting-style:opacity-0",
              "data-ending-style:scale-95 data-ending-style:opacity-0 motion-reduce:transition-none",
            )}
          >
            <Menu.Group>
              <Menu.GroupLabel className="px-2 pt-1 pb-1.5 text-[10px] font-semibold tracking-wider text-muted uppercase">
                {t("appNav.switchApp")}
              </Menu.GroupLabel>
              {(apps.data ?? []).map((other) => (
                <Menu.LinkItem
                  key={other.id}
                  closeOnClick
                  render={
                    <Link
                      href={section ? `/agents/${other.id}/${section}` : `/agents/${other.id}`}
                    />
                  }
                  className="flex cursor-pointer items-center justify-between gap-2 rounded-control px-2 py-1.5 text-[13px] outline-hidden select-none data-highlighted:bg-foreground/5"
                >
                  <span className={cx("truncate", other.id === appId && "font-medium")}>
                    {other.name}
                  </span>
                  {other.id === appId ? (
                    <Check size={14} aria-hidden="true" className="shrink-0 text-muted" />
                  ) : null}
                </Menu.LinkItem>
              ))}
            </Menu.Group>
            <Menu.Separator className="my-1 h-px bg-border" />
            <Menu.LinkItem
              closeOnClick
              render={<Link href="/agents" />}
              className="flex cursor-pointer items-center justify-between gap-2 rounded-control px-2 py-1.5 text-[13px] text-muted outline-hidden select-none data-highlighted:bg-foreground/5 data-highlighted:text-foreground"
            >
              {t("appNav.allApps")}
              <ArrowRight size={13} aria-hidden="true" className="shrink-0" />
            </Menu.LinkItem>
          </Menu.Popup>
        </Menu.Positioner>
      </Menu.Portal>
    </Menu.Root>
  );
}

function AppTopBar({
  appId,
  appLabel,
  widthClass,
}: {
  appId: string;
  appLabel: ReactNode;
  widthClass: string;
}) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const base = `/agents/${appId}`;
  const deploymentId = pathname.match(/^\/agents\/[^/]+\/deployments\/([^/]+)/)?.[1];
  const roleId = pathname.match(/^\/agents\/[^/]+\/roles\/([^/]+)/)?.[1];
  const segment = sectionOf(pathname, base);
  const section = segment ? APP_NAV.find((item) => item.segment === segment) : undefined;

  const items: BreadcrumbItem[] = [{ label: t("nav.apps"), href: "/agents" }];
  let backHref: string | undefined;
  let backLabel: string | undefined;

  if (deploymentId) {
    backHref = `${base}/deployments`;
    backLabel = t("deployments.back");
    items.push(
      { label: appLabel, href: base },
      { label: t("appNav.deployments"), href: backHref },
      { label: <DeploymentCrumbLabel appId={appId} deploymentId={deploymentId} /> },
    );
  } else if (roleId) {
    backHref = `${base}/roles`;
    backLabel = t("roles.back");
    items.push(
      { label: appLabel, href: base },
      { label: t("appNav.roles"), href: backHref },
      { label: <RoleCrumbLabel appId={appId} roleId={roleId} /> },
    );
  } else if (section) {
    items.push({ label: appLabel, href: base }, { label: t(section.label) });
  } else {
    items.push({ label: appLabel }, { label: t("appNav.overview") });
  }

  return (
    <div className="sticky top-0 z-20 shrink-0 border-b border-border bg-background/80 backdrop-blur-sm">
      <div
        className={cx(
          "mx-auto flex h-12 w-full items-center justify-between gap-4 px-6 md:px-8",
          widthClass,
        )}
      >
        <Breadcrumbs
          ariaLabel={t("nav.breadcrumb")}
          backHref={backHref}
          backLabel={backLabel}
          items={items}
        />
        <ReadinessBadge appId={appId} />
      </div>
    </div>
  );
}

function DeploymentCrumbLabel({ appId, deploymentId }: { appId: string; deploymentId: string }) {
  const { t } = useTranslation();
  const deployments = useQuery(listAppDeploymentsOptions({ path: { app_id: appId } }));
  if (deploymentId === "console") return t("deployments.kinds.console");
  const match = deployments.data?.find((d) => d.id === deploymentId);
  if (match?.kind === "console") return t("deployments.kinds.console");
  return match ? match.name : <Skeleton className="h-4 w-24" />;
}

function RoleCrumbLabel({ appId, roleId }: { appId: string; roleId: string }) {
  const roles = useQuery(listRolesOptions({ path: { app_id: appId } }));
  const match = roles.data?.find((r) => r.id === roleId);
  return match ? match.name : <Skeleton className="h-4 w-20" />;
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
      <div
        role="status"
        aria-label={t("common.loading")}
        className="skeleton-reveal flex flex-col gap-6"
      >
        <div className="flex flex-col gap-1.5">
          <Skeleton className="h-7 w-40" />
          <Skeleton className="h-4 w-72 max-w-full" />
        </div>
        <ListCardSkeleton rows={3} dot={false} />
      </div>
    );
  }
  return <>{children(app.data)}</>;
}
