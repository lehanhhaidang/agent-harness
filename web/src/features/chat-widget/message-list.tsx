"use client";

import { ArrowRight, Sparkles } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { type ApprovalDecision, ERROR_CODES, type InputAction } from "@/shared/api";
import { cx } from "@/shared/ui";

import { AUTO_SCROLL_THRESHOLD_PX, THINKING_DOT_DELAYS } from "./chat-constants";
import type { ChatMessage, ToolLine } from "./chat-reducer";
import { ChatMarkdown } from "./chat-markdown";
import { MessageSources } from "./message-sources";
import { ToolActivity } from "./tool-activity";
import { useStreamedText } from "./use-streamed-text";
import { AnsweredQuestions, type AnswerContent, type AnswerResult } from "./question-card";
import { type DecisionResult, WaitingRequests } from "./waiting-requests";

export type DecideRequest = (
  runId: string,
  requestId: string,
  decision: ApprovalDecision,
) => Promise<DecisionResult>;
export type AnswerRequest = (
  runId: string,
  requestId: string,
  action: InputAction,
  content?: AnswerContent,
) => Promise<AnswerResult>;

/** The conversation, newest at the bottom; new text is announced politely. */
export function MessageList({
  messages,
  adminFixHref,
  title,
  welcomeMessage,
  starterPrompts,
  onSelectPrompt,
  onDecide,
  onAnswer,
}: {
  messages: ChatMessage[];
  adminFixHref?: string;
  title?: string;
  welcomeMessage?: string | null;
  starterPrompts?: readonly string[];
  onSelectPrompt?: (prompt: string) => void;
  onDecide: DecideRequest;
  onAnswer: AnswerRequest;
}) {
  const { t } = useTranslation();
  const listRef = useRef<HTMLDivElement>(null);
  const contentRef = useRef<HTMLOListElement>(null);
  const stickToBottom = useRef(true);
  const last = messages.at(-1);
  const lastText = last?.text;
  const lastSteps = (last?.tools?.length ?? 0) + (last?.waiting?.requests.length ?? 0);
  const active = last?.status === "pending" || last?.status === "streaming";

  function handleScroll() {
    const el = listRef.current;
    if (!el) return;
    stickToBottom.current =
      el.scrollHeight - el.scrollTop - el.clientHeight < AUTO_SCROLL_THRESHOLD_PX;
  }

  // Always scroll down when a new message is added.
  useEffect(() => {
    const el = listRef.current;
    if (!el) return;
    stickToBottom.current = true;
    el.scrollTop = el.scrollHeight;
  }, [messages.length]);

  // While streaming, keep following the bottom unless the user scrolled up to read.
  useEffect(() => {
    const el = listRef.current;
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight;
  }, [lastText, lastSteps]);

  useEffect(() => {
    const el = listRef.current;
    const content = contentRef.current;
    if (!active || !el || !content || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => {
      if (stickToBottom.current) el.scrollTop = el.scrollHeight;
    });
    observer.observe(content);
    return () => observer.disconnect();
  }, [active]);

  // `relative` keeps the messages' `sr-only` labels inside this scroll area. They are absolutely positioned,
  // so without it they make the whole page as tall as the conversation.
  return (
    <div
      ref={listRef}
      onScroll={handleScroll}
      className="relative min-h-0 flex-1 overflow-y-auto px-4 py-3"
      aria-live="polite"
    >
      {messages.length === 0 ? (
        <EmptyWelcome
          title={title || t("widget.title")}
          welcomeMessage={welcomeMessage || t("widget.empty")}
          starterPrompts={starterPrompts}
          onSelectPrompt={onSelectPrompt}
        />
      ) : (
        <ol ref={contentRef} className="flex flex-col gap-3.5">
          {messages.map((message) => (
            <MessageBubble
              key={message.id}
              message={message}
              adminFixHref={adminFixHref}
              onDecide={onDecide}
              onAnswer={onAnswer}
            />
          ))}
        </ol>
      )}
    </div>
  );
}

function EmptyWelcome({
  title,
  welcomeMessage,
  starterPrompts,
  onSelectPrompt,
}: {
  title: string;
  welcomeMessage: string;
  starterPrompts?: readonly string[];
  onSelectPrompt?: (prompt: string) => void;
}) {
  return (
    <div className="flex h-full flex-col justify-between gap-4 py-4">
      <div className="flex flex-col items-center gap-2.5 px-3 pt-6 text-center">
        <span
          aria-hidden="true"
          className="flex size-11 items-center justify-center rounded-2xl bg-primary text-primary-foreground shadow-sm"
        >
          <Sparkles size={20} />
        </span>
        <div className="text-sm font-semibold">{title}</div>
        <p className="max-w-xs text-xs leading-relaxed text-muted">{welcomeMessage}</p>
      </div>
      {starterPrompts && starterPrompts.length > 0 && onSelectPrompt ? (
        <div className="flex flex-col gap-1.5">
          {starterPrompts.map((prompt) => (
            <button
              key={prompt}
              type="button"
              onClick={() => onSelectPrompt(prompt)}
              className="group flex w-full cursor-pointer items-center justify-between gap-2 rounded-xl border border-border bg-surface px-3.5 py-2.5 text-left text-xs text-foreground transition-colors hover:border-muted/55 hover:bg-foreground/4"
            >
              <span className="line-clamp-2">{prompt}</span>
              <ArrowRight
                size={13}
                aria-hidden="true"
                className="shrink-0 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-foreground"
              />
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}

type AnswerPart = { key: string; text: string } | { key: string; lines: ToolLine[] };

/** The answer cut where tools were called: text, then the calls made after it, then the next text. */
function answerParts(message: ChatMessage, text: string): AnswerPart[] {
  const parts: AnswerPart[] = [];
  let from = 0;
  for (const line of message.tools ?? []) {
    const slice = text.slice(from, line.at);
    if (slice.trim()) parts.push({ key: `t${from}`, text: slice });
    from = Math.max(from, line.at);
    const last = parts.at(-1);
    if (last && "lines" in last) last.lines.push(line);
    else parts.push({ key: `c${line.id}`, lines: [line] });
  }
  const rest = text.slice(from);
  if (rest.trim()) parts.push({ key: `t${from}`, text: rest });
  return parts;
}

/**
 * Whether to show that more is coming: nothing is written yet, the last thing shown is a finished call, or the answer
 * waits for something nobody here has to answer, such as a workflow.
 */
function isThinking(message: ChatMessage, parts: AnswerPart[]): boolean {
  if (message.status === "waiting") return !message.waiting?.requests.length;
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
  onAnswer,
}: {
  message: ChatMessage;
  adminFixHref?: string;
  onDecide: DecideRequest;
  onAnswer: AnswerRequest;
}) {
  const { t } = useTranslation();
  const { runId } = message;
  const streaming = message.status === "streaming";
  const shownText = useStreamedText(message.role === "assistant" ? message.text : "", streaming);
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
  const parts = answerParts(message, shownText);
  const thinking = isThinking(message, parts);
  const complete = message.status !== "pending" && !streaming;
  const lastPart = parts.at(-1);
  return (
    <li className="flex flex-col items-start gap-1.5">
      <span className="sr-only">{t("widget.assistant")}</span>
      {parts.map((part) =>
        "lines" in part ? (
          <ToolActivity key={part.key} lines={part.lines} />
        ) : (
          <div key={part.key} className={cx(BUBBLE, "min-w-0 bg-background")}>
            <ChatMarkdown content={part.text} sources={message.sources} />
            {streaming && !thinking && lastPart?.key === part.key ? (
              <span
                aria-hidden="true"
                className="mt-1 inline-block h-3.5 w-1.5 animate-pulse rounded-xs bg-primary/70 motion-reduce:animate-none"
              />
            ) : null}
          </div>
        ),
      )}
      {thinking ? <ThinkingDots label={t("widget.thinking")} /> : null}
      {message.questions?.length ? <AnsweredQuestions questions={message.questions} /> : null}
      {message.waiting && runId ? (
        <WaitingRequests
          waiting={message.waiting}
          onDecide={(requestId, decision) => onDecide(runId, requestId, decision)}
          onAnswer={(requestId, action, content) => onAnswer(runId, requestId, action, content)}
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
  if (message.errorCode === ERROR_CODES.workflowFailed && message.text) return null;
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

function ThinkingDots({ label }: { label: string }) {
  return (
    <div className={cx(BUBBLE, "flex items-center gap-1 bg-background py-3")} role="status">
      <span className="sr-only">{label}</span>
      {THINKING_DOT_DELAYS.map((delay) => (
        <span
          key={delay}
          aria-hidden="true"
          style={{ animationDelay: delay }}
          className="size-1.5 animate-bounce rounded-full bg-muted motion-reduce:animate-none"
        />
      ))}
    </div>
  );
}
