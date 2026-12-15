"use client";

import { useQueryClient } from "@tanstack/react-query";
import { History, Sparkles, SquarePen, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { DeploymentAppearanceSchema } from "@/shared/api";
import { cx, Tooltip, TooltipProvider } from "@/shared/ui";

import { ChatComposer } from "./chat-composer";
import { ConversationList } from "./conversation-list";
import { MessageList } from "./message-list";
import { type ChatAuth, useChatStream } from "./use-chat-stream";
import {
  conversationListKey,
  fetchConversationMessages,
  useDeleteWidgetConversation,
  useWidgetConversations,
} from "./use-conversation-history";

type PanelProps = {
  auth: ChatAuth;
  scopeKey: string;
  historyEnabled?: boolean;
  appearance?: DeploymentAppearanceSchema;
  /** Console only: where the admin fixes an app that is not ready. */
  adminFixHref?: string;
  onClose?: () => void;
};

const iconBtnClass = cx(
  "flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-control text-muted",
  "transition-colors hover:bg-foreground/6 hover:text-foreground",
  "disabled:cursor-not-allowed disabled:opacity-45 motion-reduce:transition-none",
);

/** Header, slide-over history drawer, conversation, and composer of an admitted widget visitor. */
export function ChatPanel({
  auth,
  scopeKey,
  historyEnabled = true,
  appearance,
  adminFixHref,
  onClose,
}: PanelProps) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [drawerOpen, setDrawerOpen] = useState(false);

  const refreshList = () => {
    if (historyEnabled) {
      void queryClient.invalidateQueries({ queryKey: conversationListKey(scopeKey) });
    }
  };
  const { state, ask, decide, answer, loadConversation, stop, reset } = useChatStream(
    auth,
    refreshList,
  );
  const history = useWidgetConversations(auth, scopeKey, historyEnabled && drawerOpen);
  const remove = useDeleteWidgetConversation(auth, scopeKey);

  const headerTitle = appearance?.title || t("widget.title");
  const headerSubtitle = appearance?.subtitle || null;

  async function selectConversation(conversationId: string) {
    setDrawerOpen(false);
    try {
      const loaded = await fetchConversationMessages(auth, conversationId);
      loadConversation(conversationId, loaded.messages);
    } catch {
      // Keep current state if the conversation vanished concurrently.
    }
  }

  function deleteConversation(conversationId: string) {
    remove.mutate(conversationId, {
      onSuccess: () => {
        if (state.conversationId === conversationId) reset();
      },
    });
  }

  return (
    <TooltipProvider>
      <div className="relative flex h-full flex-col overflow-hidden bg-background text-foreground">
        <header className="flex shrink-0 items-center justify-between gap-2 border-b border-border bg-surface px-4 py-3">
          <div className="flex min-w-0 items-center gap-2.5">
            <span
              aria-hidden="true"
              className="flex size-8 shrink-0 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-xs"
            >
              <Sparkles size={15} />
            </span>
            <div className="min-w-0">
              <h1 className="truncate text-sm font-semibold leading-tight">{headerTitle}</h1>
              {headerSubtitle ? (
                <p className="mt-0.5 truncate text-[11px] leading-tight text-muted">
                  {headerSubtitle}
                </p>
              ) : null}
            </div>
          </div>

          <div className="flex items-center gap-0.5">
            {historyEnabled ? (
              <Tooltip label={t("widget.history")} side="bottom">
                <button
                  type="button"
                  aria-label={t("widget.history")}
                  aria-expanded={drawerOpen}
                  onClick={() => setDrawerOpen((open) => !open)}
                  className={cx(iconBtnClass, drawerOpen && "bg-foreground/8 text-foreground")}
                >
                  <History size={15} aria-hidden="true" />
                </button>
              </Tooltip>
            ) : null}
            <Tooltip label={t("widget.newChat")} side="bottom">
              <button
                type="button"
                aria-label={t("widget.newChat")}
                disabled={state.busy}
                onClick={() => {
                  setDrawerOpen(false);
                  reset();
                }}
                className={iconBtnClass}
              >
                <SquarePen size={15} aria-hidden="true" />
              </button>
            </Tooltip>
            {onClose ? (
              <Tooltip label={t("widget.close")} side="bottom">
                <button
                  type="button"
                  aria-label={t("widget.close")}
                  onClick={onClose}
                  className={iconBtnClass}
                >
                  <X size={16} aria-hidden="true" />
                </button>
              </Tooltip>
            ) : null}
          </div>
        </header>

        {historyEnabled && drawerOpen ? (
          <aside
            aria-label={t("widget.history")}
            className="absolute inset-x-0 top-[57px] bottom-0 z-10 flex flex-col border-b border-border bg-background"
          >
            <ConversationList
              conversations={history.data}
              loading={!history.data && !history.isError}
              activeId={state.conversationId}
              busy={state.busy}
              onSelect={(id) => void selectConversation(id)}
              onDelete={deleteConversation}
            />
          </aside>
        ) : null}

        <MessageList
          messages={state.messages}
          adminFixHref={adminFixHref}
          title={headerTitle}
          welcomeMessage={appearance?.welcome_message}
          starterPrompts={appearance?.starter_prompts}
          onSelectPrompt={ask}
          onDecide={decide}
          onAnswer={answer}
        />
        <ChatComposer
          busy={state.busy}
          canStop={state.runId !== null}
          onAsk={ask}
          onStop={stop}
          refusal={state.refusal}
        />
      </div>
    </TooltipProvider>
  );
}
