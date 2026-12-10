"use client";

import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { cx } from "@/shared/ui";

import type { ApprovalDecision } from "@/shared/api";

import type { ChatMessage, ToolLine } from "./chat-reducer";
import { ChatMarkdown } from "./chat-markdown";
import { MessageSources } from "./message-sources";
import { ToolActivity } from "./tool-activity";
import { type DecisionResult, WaitingRequests } from "./waiting-requests";

export type DecideRequest = (
  runId: string,
  requestId: string,
  decision: ApprovalDecision,
) => Promise<DecisionResult>;

/** The conversation, newest at the bottom; new text is announced politely. */
export function MessageList({
  messages,
  adminFixHref,
  onDecide,
}: {
  messages: ChatMessage[];
  adminFixHref?: string;
  onDecide: DecideRequest;
}) {
  const { t } = useTranslation();
  const listRef = useRef<HTMLDivElement>(null);
  const last = messages.at(-1);
  const lastText = last?.text;
  const lastSteps = (last?.tools?.length ?? 0) + (last?.waiting?.requests.length ?? 0);

  // Scroll only the message container itself so the iframe document never shifts.
  useEffect(() => {
    const el = listRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages.length, lastText, lastSteps]);

  return (
    <div ref={listRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-3" aria-live="polite">
      {messages.length === 0 ? (
        <p className="pt-8 text-center text-sm text-muted">{t("widget.empty")}</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {messages.map((message) => (
            <MessageBubble
              key={message.id}
              message={message}
              adminFixHref={adminFixHref}
              onDecide={onDecide}
            />
          ))}
        </ol>
      )}
    </div>
  );
}

type AnswerPart = { key: string; text: string } | { key: string; lines: ToolLine[] };

/** The answer cut where tools were called: text, then the calls made after it, then the next text. */
function answerParts(message: ChatMessage): AnswerPart[] {
  const parts: AnswerPart[] = [];
  let from = 0;
  for (const line of message.tools ?? []) {
    const text = message.text.slice(from, line.at);
    if (text.trim()) parts.push({ key: `t${from}`, text });
    from = Math.max(from, line.at);
    const last = parts.at(-1);
    if (last && "lines" in last) last.lines.push(line);
    else parts.push({ key: `c${line.id}`, lines: [line] });
  }
  const rest = message.text.slice(from);
  if (rest.trim()) parts.push({ key: `t${from}`, text: rest });
  return parts;
}

/** Whether to show that more is coming: nothing is written yet, or the last thing shown is a finished call. */
function isThinking(message: ChatMessage, parts: AnswerPart[]): boolean {
  if (message.status !== "pending" && message.status !== "streaming") return false;
  const last = parts.at(-1);
  if (!last) return true;
  return "lines" in last && last.lines.every((line) => line.status !== "running");
}

const BUBBLE = "max-w-[85%] rounded-panel px-3 py-2 text-sm";

function MessageBubble({
  message,
  adminFixHref,
  onDecide,
}: {
  message: ChatMessage;
  adminFixHref?: string;
  onDecide: DecideRequest;
}) {
  const { t } = useTranslation();
  const { runId } = message;
  if (message.role === "user") {
    return (
      <li className="flex flex-col items-end gap-1">
        <span className="sr-only">{t("widget.you")}</span>
        <div
          className={cx(
            BUBBLE,
            "bg-primary break-words whitespace-pre-wrap text-primary-foreground",
          )}
        >
          {message.text}
        </div>
      </li>
    );
  }
  const parts = answerParts(message);
  const complete = message.status !== "pending" && message.status !== "streaming";
  return (
    <li className="flex flex-col items-start gap-1.5">
      <span className="sr-only">{t("widget.assistant")}</span>
      {parts.map((part) =>
        "lines" in part ? (
          <ToolActivity key={part.key} lines={part.lines} />
        ) : (
          <div key={part.key} className={cx(BUBBLE, "min-w-0 bg-background")}>
            <ChatMarkdown content={part.text} />
          </div>
        ),
      )}
      {isThinking(message, parts) ? <div className={cx(BUBBLE, "bg-background")}>…</div> : null}
      {message.waiting && runId ? (
        <WaitingRequests
          waiting={message.waiting}
          onDecide={(requestId, decision) => onDecide(runId, requestId, decision)}
        />
      ) : null}
      {message.sources && complete ? <MessageSources sources={message.sources} /> : null}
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
