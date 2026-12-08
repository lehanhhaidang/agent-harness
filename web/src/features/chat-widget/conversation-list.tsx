"use client";

import { useTranslation } from "react-i18next";

import type { ConversationSummaryResponse } from "@/shared/api";
import { cx, Skeleton } from "@/shared/ui";

type ConversationListProps = {
  conversations: readonly ConversationSummaryResponse[] | undefined;
  loading: boolean;
  activeId: string | null;
  busy: boolean;
  onSelect: (conversationId: string) => void;
  onDelete: (conversationId: string) => void;
};

/** Selectable past conversations with per-row delete controls, shared by widget drawer and standalone sidebar. */
export function ConversationList({
  conversations,
  loading,
  activeId,
  busy,
  onSelect,
  onDelete,
}: ConversationListProps) {
  const { t } = useTranslation();

  if (loading) {
    return (
      <div className="flex flex-col gap-2 p-3" role="status" aria-label={t("common.loading")}>
        <Skeleton className="h-8 w-full rounded-control" />
        <Skeleton className="h-8 w-5/6 rounded-control" />
        <Skeleton className="h-8 w-4/6 rounded-control" />
      </div>
    );
  }

  if (!conversations || conversations.length === 0) {
    return (
      <p className="px-3 py-6 text-center text-xs text-muted">{t("widget.noConversations")}</p>
    );
  }

  return (
    <ul className="flex flex-col gap-1 overflow-y-auto p-2">
      {conversations.map((conv) => {
        const active = conv.id === activeId;
        const label = conv.title || t("widget.untitledChat");
        return (
          <li
            key={conv.id}
            className={cx(
              "group flex items-center gap-1 rounded-control px-2 py-1.5 text-sm transition",
              active
                ? "bg-background font-medium text-foreground"
                : "text-muted hover:bg-background/60 hover:text-foreground",
            )}
          >
            <button
              type="button"
              disabled={busy}
              onClick={() => onSelect(conv.id)}
              className="min-w-0 flex-1 cursor-pointer truncate text-left disabled:cursor-not-allowed"
              title={label}
            >
              {label}
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onDelete(conv.id)}
              aria-label={t("widget.deleteChat", { title: label })}
              className="shrink-0 cursor-pointer rounded px-1.5 py-0.5 text-xs text-muted opacity-70 hover:bg-surface hover:text-danger hover:opacity-100 disabled:cursor-not-allowed"
            >
              ×
            </button>
          </li>
        );
      })}
    </ul>
  );
}
