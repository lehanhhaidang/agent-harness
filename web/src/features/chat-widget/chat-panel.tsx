"use client";

import { useQueryClient } from "@tanstack/react-query";
import { History, SquarePen, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/shared/ui";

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
  /** Console only: where the admin fixes an app that is not ready. */
  adminFixHref?: string;
  onClose?: () => void;
};

/** Header, slide-over history drawer, conversation, and composer of an admitted widget visitor. */
export function ChatPanel({
  auth,
  scopeKey,
  historyEnabled = true,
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
  const { state, ask, decide, loadConversation, stop, reset } = useChatStream(auth, refreshList);
  const history = useWidgetConversations(auth, scopeKey, historyEnabled && drawerOpen);
  const remove = useDeleteWidgetConversation(auth, scopeKey);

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
    <div className="relative flex h-full flex-col overflow-hidden bg-surface">
      <header className="flex shrink-0 items-center gap-2 border-b border-border px-4 py-3">
        {historyEnabled ? (
          <Button
            variant="secondary"
            className="h-8 px-2.5"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen((open) => !open)}
          >
            <History size={14} aria-hidden="true" className="shrink-0" />
            {t("widget.history")}
          </Button>
        ) : null}
        <h1 className="min-w-0 flex-1 truncate text-base font-semibold">{t("widget.title")}</h1>
        <Button
          variant="secondary"
          className="h-8 px-3"
          disabled={state.busy}
          onClick={() => {
            setDrawerOpen(false);
            reset();
          }}
        >
          <SquarePen size={14} aria-hidden="true" className="shrink-0" />
          {t("widget.newChat")}
        </Button>
        {onClose ? (
          <Button
            variant="secondary"
            className="h-8 px-2.5"
            onClick={onClose}
            aria-label={t("widget.close")}
          >
            <X size={15} aria-hidden="true" />
          </Button>
        ) : null}
      </header>
      {historyEnabled && drawerOpen ? (
        <aside
          aria-label={t("widget.history")}
          className="absolute inset-x-0 top-[57px] bottom-0 z-10 flex flex-col border-b border-border bg-surface"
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
      <MessageList messages={state.messages} adminFixHref={adminFixHref} onDecide={decide} />
      <ChatComposer
        busy={state.busy}
        canStop={state.runId !== null}
        onAsk={ask}
        onStop={stop}
        refusal={state.refusal}
      />
    </div>
  );
}
