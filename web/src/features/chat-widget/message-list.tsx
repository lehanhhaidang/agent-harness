"use client";

import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { cx } from "@/shared/ui";

import type { ChatMessage } from "./chat-reducer";
import { ChatMarkdown } from "./chat-markdown";
import { MessageSources } from "./message-sources";

/** The conversation, newest at the bottom; new text is announced politely. */
export function MessageList({
  messages,
  adminFixHref,
}: {
  messages: ChatMessage[];
  adminFixHref?: string;
}) {
  const { t } = useTranslation();
  const listRef = useRef<HTMLDivElement>(null);
  const lastText = messages.at(-1)?.text;

  // Scroll only the message container itself so the iframe document never shifts.
  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, lastText]);

  return (
    <div ref={listRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-3" aria-live="polite">
      {messages.length === 0 ? (
        <p className="pt-8 text-center text-sm text-muted">{t("widget.empty")}</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {messages.map((message) => (
            <MessageBubble key={message.id} message={message} adminFixHref={adminFixHref} />
          ))}
        </ol>
      )}
    </div>
  );
}

function MessageBubble({ message, adminFixHref }: { message: ChatMessage; adminFixHref?: string }) {
  const { t } = useTranslation();
  const mine = message.role === "user";
  const waiting = message.status === "pending" || message.status === "streaming";
  return (
    <li className={cx("flex flex-col gap-1", mine ? "items-end" : "items-start")}>
      <span className="sr-only">{mine ? t("widget.you") : t("widget.assistant")}</span>
      {message.text || waiting ? (
        <div
          className={cx(
            "max-w-[85%] rounded-panel px-3 py-2 text-sm",
            mine
              ? "bg-primary text-primary-foreground whitespace-pre-wrap break-words"
              : "min-w-0 bg-background",
          )}
        >
          {mine || !message.text ? message.text || "…" : <ChatMarkdown content={message.text} />}
        </div>
      ) : null}
      {message.sources && !waiting ? <MessageSources sources={message.sources} /> : null}
      <AnswerStatus message={message} adminFixHref={adminFixHref} />
    </li>
  );
}

function AnswerStatus({ message, adminFixHref }: { message: ChatMessage; adminFixHref?: string }) {
  const { t, i18n } = useTranslation();
  if (message.status === "stopped") {
    return <span className="text-xs text-muted">{t("widget.stopped")}</span>;
  }
  if (message.status !== "error") return null;
  const key = `widget.errors.${message.errorCode ?? "unknown"}`;
  // Error codes come from the server, so the key is only known at run time.
  const text = i18n.exists(key) ? t(key as "widget.errors.unknown") : t("widget.errors.unknown");
  return (
    <span role="alert" className="text-xs text-danger">
      {text}
      {adminFixHref && message.errorCode === "not_configured" ? (
        <>
          {" "}
          <a href={adminFixHref} target="_top" className="font-medium underline">
            {t("widget.openReadiness")}
          </a>
        </>
      ) : null}
    </span>
  );
}
