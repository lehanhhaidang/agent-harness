"use client";

import { useTranslation } from "react-i18next";

import { Button } from "@/shared/ui";

import { ChatComposer } from "./chat-composer";
import { MessageList } from "./message-list";
import { useChatStream } from "./use-chat-stream";

type PanelProps = {
  auth: Parameters<typeof useChatStream>[0];
  onClose: () => void;
};

/** Header, conversation, and composer of an admitted visitor. */
export function ChatPanel({ auth, onClose }: PanelProps) {
  const { t } = useTranslation();
  const { state, ask, stop, reset } = useChatStream(auth);

  return (
    <div className="flex h-full flex-col overflow-hidden bg-surface">
      <header className="flex shrink-0 items-center gap-2 border-b border-border px-4 py-3">
        <h1 className="flex-1 text-base font-semibold">{t("widget.title")}</h1>
        <Button variant="secondary" className="h-8 px-3" disabled={state.busy} onClick={reset}>
          {t("widget.newChat")}
        </Button>
        <Button
          variant="secondary"
          className="h-8 px-3"
          onClick={onClose}
          aria-label={t("widget.close")}
        >
          ×
        </Button>
      </header>
      <MessageList messages={state.messages} />
      <ChatComposer busy={state.busy} canStop={state.runId !== null} onAsk={ask} onStop={stop} />
    </div>
  );
}
