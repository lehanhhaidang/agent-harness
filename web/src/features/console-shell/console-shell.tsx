"use client";

import {
  BookOpen,
  Cable,
  Cpu,
  FlaskConical,
  LayoutGrid,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  ScrollText,
  ShieldCheck,
  Sun,
  Users,
  Workflow,
  Wrench,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { useTranslation } from "react-i18next";

import { usePendingApprovals } from "@/features/approvals";
import { SessionGuard, SignOutButton } from "@/features/session";
import { SetupAgentLauncher } from "@/features/setup-agent";
import { useToolsToReview } from "@/features/tools";
import { fallbackLanguage, supportedLanguages, useLanguagePreference } from "@/shared/i18n";
import { useIsHydrated, useThemePreference } from "@/shared/theme";
import { cx, Tooltip, TooltipProvider } from "@/shared/ui";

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

import { ROUTE_PATTERNS, ROUTES } from "@/shared/routes";
import { SIDEBAR_CHANGE_EVENT, SIDEBAR_STORAGE_KEY } from "@/shared/storage";
/** The sidebar, grouped by what the workspace holds (spec P4-04, item 2). */
const NAV_GROUPS = [
  {
    label: "nav.groups.build",
    items: [
      { href: ROUTES.agents, label: "nav.apps", icon: LayoutGrid },
      { href: ROUTES.workflows, label: "nav.workflows", icon: Workflow },
      { href: ROUTES.knowledge, label: "nav.knowledge", icon: BookOpen },
      { href: ROUTES.tools, label: "nav.tools", icon: Wrench },
      { href: ROUTES.connections, label: "nav.connections", icon: Cable },
    ],
  },
  {
    label: "nav.groups.operate",
    items: [
      { href: ROUTES.evaluations, label: "nav.evaluation", icon: FlaskConical },
      { href: ROUTES.approvals, label: "nav.approvals", icon: ShieldCheck },
      { href: ROUTES.auditLog, label: "nav.auditLog", icon: ScrollText },
    ],
  },
  {
    label: "nav.groups.workspace",
    items: [
      { href: ROUTES.providers, label: "nav.providers", icon: Cpu },
      { href: ROUTES.members, label: "nav.members", icon: Users },
    ],
  },
] as const;

const APP_DETAIL_PATH = ROUTE_PATTERNS.appOrWorkflowDetail;
/** Keyboard shortcut that expands or collapses the workspace sidebar (as in Linear and Notion). */
const TOGGLE_SIDEBAR_KEY = "[";

/**
 * Frame of every signed-in page. The workspace navigation stays expanded by default — even inside
 * an app — and collapses into a 52px icon rail only when the admin toggles it (button or `[` key),
 * remembering that choice in localStorage. The workflow editor needs the width, so it starts there with the rail and
 * leaves the remembered choice alone.
 */
export function ConsoleShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const inApp = APP_DETAIL_PATH.test(pathname);
  const inWorkflow = ROUTE_PATTERNS.workflowDetail.test(pathname);
  const [expanded, toggle] = useSidebarExpanded(inWorkflow);

  return (
    <SessionGuard>
      <div
        className={cx(
          "flex flex-col md:flex-row",
          // The workflow pages fill the window and scroll inside their own panels.
          inWorkflow ? "h-dvh overflow-hidden" : "min-h-screen",
        )}
      >
        <WorkspaceSidebar expanded={expanded} onToggle={toggle} />
        <main
          className={
            inApp
              ? "flex min-h-0 min-w-0 flex-1 flex-col"
              : "mx-auto flex w-full max-w-5xl min-w-0 flex-1 flex-col gap-6 px-6 py-7 md:px-8"
          }
        >
          {children}
        </main>
        <SetupAgentLauncher docked={inWorkflow} />
      </div>
    </SessionGuard>
  );
}

function readSidebarExpanded(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) !== "false";
  } catch {
    return true;
  }
}

function subscribeSidebarExpanded(onChange: () => void): () => void {
  window.addEventListener("storage", onChange);
  window.addEventListener(SIDEBAR_CHANGE_EVENT, onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(SIDEBAR_CHANGE_EVENT, onChange);
  };
}

/**
 * Expanded by default; toggled via button or `[` and remembered across reloads. While `compact`, it starts collapsed
 * and a toggle lasts only until the admin leaves the compact pages.
 */
function useSidebarExpanded(compact: boolean): [boolean, () => void] {
  const remembered = useSyncExternalStore(
    subscribeSidebarExpanded,
    readSidebarExpanded,
    () => true,
  );
  const [opened, setOpened] = useState(false);
  if (!compact && opened) setOpened(false);

  const toggle = useCallback(() => {
    if (compact) {
      setOpened((value) => !value);
      return;
    }
    try {
      window.localStorage.setItem(SIDEBAR_STORAGE_KEY, String(!readSidebarExpanded()));
    } catch {
      // Storage may be unavailable in private browsing.
    }
    window.dispatchEvent(new Event(SIDEBAR_CHANGE_EVENT));
  }, [compact]);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== TOGGLE_SIDEBAR_KEY || event.metaKey || event.ctrlKey || event.altKey) {
        return;
      }
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) return;
      event.preventDefault();
      toggle();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [toggle]);

  return [compact ? opened : remembered, toggle];
}

function useNavCounts(): Partial<Record<string, number>> {
  return {
    "/tools": useToolsToReview(),
    "/approvals": usePendingApprovals(),
  };
}

function WorkspaceSidebar({ expanded, onToggle }: { expanded: boolean; onToggle: () => void }) {
  const { t } = useTranslation();
  const pathname = usePathname();
  const counts = useNavCounts();
  const toggleLabel = expanded ? t("nav.collapseSidebar") : t("nav.expandSidebar");
  const ToggleIcon = expanded ? PanelLeftClose : PanelLeftOpen;

  return (
    <TooltipProvider>
      <aside
        data-expanded={expanded || undefined}
        className={cx(
          "flex shrink-0 items-center justify-between gap-2 overflow-hidden border-b border-border bg-surface px-2 py-2",
          "md:sticky md:top-0 md:h-screen md:flex-col md:items-stretch md:border-r md:border-b-0 md:py-2.5",
          "md:transition-[width] md:duration-200 md:ease-out motion-reduce:transition-none",
          expanded ? "md:w-[220px]" : "md:w-[52px]",
        )}
      >
        <div className="flex min-w-0 items-center gap-1 max-md:overflow-x-scroll md:flex-col md:items-stretch md:gap-3">
          <div
            className={cx(
              "hidden h-8 items-center md:flex",
              expanded ? "justify-between gap-2 pl-1.5" : "justify-center",
            )}
          >
            {expanded ? (
              <Link href="/agents" className="flex min-w-0 items-center gap-2">
                <span
                  aria-hidden="true"
                  className="flex size-5 shrink-0 items-center justify-center rounded bg-foreground text-[10px] font-bold text-background"
                >
                  H
                </span>
                <span className="truncate text-sm font-semibold tracking-tight whitespace-nowrap">
                  {t("appName")}
                </span>
              </Link>
            ) : null}
            <Tooltip label={toggleLabel} shortcut={TOGGLE_SIDEBAR_KEY} side="right">
              <button
                type="button"
                onClick={onToggle}
                aria-label={toggleLabel}
                aria-expanded={expanded}
                className="flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-control text-muted transition-colors hover:bg-foreground/5 hover:text-foreground motion-reduce:transition-none"
              >
                <ToggleIcon size={16} aria-hidden="true" />
              </button>
            </Tooltip>
          </div>
          <nav
            aria-label={t("nav.label")}
            className="flex items-center gap-0.5 md:flex-col md:items-stretch"
          >
            {NAV_GROUPS.map((group, index) => (
              <div
                key={group.label}
                role="group"
                aria-label={t(group.label)}
                className={cx(
                  "flex items-center gap-0.5 md:flex-col md:items-stretch",
                  index > 0 && "md:mt-2",
                  index > 0 && !expanded && "md:border-t md:border-border md:pt-2",
                )}
              >
                {expanded ? (
                  <p
                    aria-hidden="true"
                    className="hidden px-2 pb-1 text-[11px] font-medium tracking-wide text-muted uppercase md:block"
                  >
                    {t(group.label)}
                  </p>
                ) : null}
                {group.items.map((item) => (
                  <SidebarLink
                    key={item.href}
                    href={item.href}
                    icon={item.icon}
                    label={t(item.label)}
                    count={counts[item.href]}
                    active={pathname === item.href || pathname.startsWith(`${item.href}/`)}
                    expanded={expanded}
                  />
                ))}
              </div>
            ))}
          </nav>
        </div>
        <div
          className={cx(
            "flex items-center gap-1 md:border-t md:border-border md:pt-2.5",
            expanded ? "md:justify-between md:px-1" : "md:flex-col",
          )}
        >
          <LanguageButton expanded={expanded} />
          <div className={cx("flex items-center gap-1", !expanded && "md:flex-col")}>
            <ThemeButton expanded={expanded} />
            <Tooltip label={t("nav.signOut")} side={expanded ? "top" : "right"}>
              <SignOutButton compact />
            </Tooltip>
          </div>
        </div>
      </aside>
    </TooltipProvider>
  );
}

function SidebarLink({
  href,
  icon: Icon,
  label,
  count,
  active,
  expanded,
}: {
  href: string;
  icon: LucideIcon;
  label: string;
  count: number | undefined;
  active: boolean;
  expanded: boolean;
}) {
  const { t } = useTranslation();
  return (
    <Tooltip label={count ? `${label} (${count})` : label} side="right" disabled={expanded}>
      <Link
        href={href}
        aria-label={expanded ? undefined : label}
        aria-current={active ? "page" : undefined}
        className={cx(
          "relative flex h-9 shrink-0 items-center gap-2.5 rounded-control text-sm whitespace-nowrap",
          "transition-colors duration-150 motion-reduce:transition-none",
          expanded
            ? "w-9 justify-center md:w-auto md:justify-start md:px-2.5"
            : "w-9 justify-center",
          active
            ? "bg-foreground/8 font-medium text-foreground"
            : "text-muted hover:bg-foreground/5 hover:text-foreground",
        )}
      >
        <Icon size={16} aria-hidden="true" className="shrink-0" />
        {expanded ? (
          <span className="hidden min-w-0 flex-1 truncate md:inline">{label}</span>
        ) : null}
        {count ? (
          expanded ? (
            <span
              aria-label={t("nav.waiting", { count })}
              className="hidden min-w-5 rounded-full bg-foreground/8 px-1.5 text-center text-[11px] leading-5 font-medium text-foreground md:inline"
            >
              {count}
            </span>
          ) : (
            <span
              aria-label={t("nav.waiting", { count })}
              className="absolute top-1.5 right-1.5 size-1.5 rounded-full bg-primary"
            />
          )
        ) : null}
      </Link>
    </Tooltip>
  );
}

const footerButtonClassName =
  "flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-control text-muted transition-colors hover:bg-foreground/5 hover:text-foreground motion-reduce:transition-none";

function LanguageButton({ expanded }: { expanded: boolean }) {
  const { t } = useTranslation();
  const { language, setLanguage } = useLanguagePreference();
  const hydrated = useIsHydrated();
  const current = hydrated ? language : fallbackLanguage;
  const next =
    supportedLanguages[(supportedLanguages.indexOf(current) + 1) % supportedLanguages.length] ??
    fallbackLanguage;
  const label = `${t("nav.language")}: ${current.toUpperCase()}`;

  return (
    <Tooltip label={label} side={expanded ? "top" : "right"}>
      <button
        type="button"
        aria-label={label}
        onClick={() => setLanguage(next)}
        className={cx(footerButtonClassName, "text-[11px] font-semibold uppercase")}
      >
        {current}
      </button>
    </Tooltip>
  );
}

function ThemeButton({ expanded }: { expanded: boolean }) {
  const { t } = useTranslation();
  const { resolvedTheme, setPreference } = useThemePreference();
  const hydrated = useIsHydrated();
  const isDark = hydrated ? resolvedTheme === "dark" : true;
  const Icon = isDark ? Moon : Sun;

  return (
    <Tooltip label={t("theme.darkMode")} side={expanded ? "top" : "right"}>
      <button
        type="button"
        aria-label={t("theme.darkMode")}
        aria-pressed={isDark}
        onClick={() => setPreference(isDark ? "light" : "dark")}
        className={footerButtonClassName}
      >
        <Icon size={15} aria-hidden="true" />
      </button>
    </Tooltip>
  );
}
