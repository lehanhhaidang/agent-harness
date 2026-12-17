"use client";

import { ArrowRight, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { DialogContent, DialogRoot, DialogTrigger, GRID_CARD_CLASS } from "@/shared/ui";

/**
 * One source of tools (a built-in plugin, an imported API) as a card in a grid. The card shows what it is at a
 * glance; clicking it opens its tools, settings, and actions in a dialog, so the page stays short as sources grow.
 */
export function ToolSourceCard({
  icon: Icon,
  title,
  subtitle,
  badges,
  toolCount,
  children,
}: {
  icon: LucideIcon;
  title: string;
  subtitle?: string | null;
  badges?: ReactNode;
  toolCount: number;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <DialogRoot>
      <DialogTrigger className={GRID_CARD_CLASS}>
        <div className="flex items-start justify-between gap-3">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-control bg-foreground/6 text-foreground">
            <Icon size={18} aria-hidden="true" />
          </span>
          <span className="flex flex-wrap justify-end gap-1.5">{badges}</span>
        </div>
        <div className="flex min-w-0 flex-col gap-1">
          <span className="truncate text-sm font-medium text-foreground">{title}</span>
          {subtitle ? (
            <span className="line-clamp-2 text-xs break-words text-muted">{subtitle}</span>
          ) : null}
        </div>
        <span className="mt-auto flex items-center justify-between gap-2 text-xs text-muted">
          <span>{t("tools.toolCount", { count: toolCount })}</span>
          <span className="flex items-center gap-1 font-medium text-primary">
            {t("tools.details")}
            <ArrowRight
              size={13}
              aria-hidden="true"
              className="transition-transform duration-150 group-hover:translate-x-0.5 motion-reduce:transition-none"
            />
          </span>
        </span>
      </DialogTrigger>
      <DialogContent title={title} description={subtitle ?? undefined} className="sm:max-w-2xl!">
        <div className="flex flex-col gap-4">{children}</div>
      </DialogContent>
    </DialogRoot>
  );
}
