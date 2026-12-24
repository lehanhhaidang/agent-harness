"use client";

import { useQuery } from "@tanstack/react-query";
import { Paperclip } from "lucide-react";
import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import {
  AnsweredQuestions,
  ChatMarkdown,
  MessageSources,
  withoutCitations,
} from "@/features/chat-widget";
import { AddToQuestionSet } from "@/features/evaluation";
import { ArgumentList } from "@/features/tool-arguments";
import {
  getAppConversationOptions,
  type LoggedMessageResponse,
  type LoggedToolCallResponse,
  useApiErrorText,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import { BackButton, Badge, FormError, PanelSkeleton } from "@/shared/ui";

import { userName } from "./user-name";

/** Height of the bar that stays over the top of the page. */
const TOP_BAR_PX = 48;

/** One conversation as it was stored, with what end users do not see: tool data, model, and tokens. */
export function ConversationDetail({
  appId,
  conversationId,
}: {
  appId: string;
  conversationId: string;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const log = useQuery({
    ...getAppConversationOptions({ path: { app_id: appId, conversation_id: conversationId } }),
    staleTime: 0,
  });
  const about = log.data?.conversation;
  const section = useRef<HTMLElement>(null);
  // On a narrow screen it replaces the list, which may have been scrolled far down; loading moves it again.
  useEffect(() => {
    const shown = section.current;
    if (shown && shown.getBoundingClientRect().top < TOP_BAR_PX) shown.scrollIntoView();
  }, [log.isPending]);
  return (
    <section
      ref={section}
      aria-label={t("conversations.detail")}
      className="flex min-w-0 scroll-mt-16 flex-col gap-5 rounded-panel border border-border bg-surface p-4 lg:sticky lg:top-16 lg:max-h-[calc(100vh-5rem)] lg:overflow-y-auto"
    >
      <header className="flex items-start gap-2 border-b border-border pb-3">
        <BackButton href={ROUTES.agentConversations(appId)} label={t("conversations.back")} />
        {about ? (
          <div className="flex min-w-0 flex-col gap-0.5">
            <h2 className="text-sm font-semibold break-words">
              {about.title || t("conversations.untitled")}
            </h2>
            <p className="text-xs break-words text-muted">
              {userName(about.user, (id) => t("conversations.visitor", { id }))} ·{" "}
              {about.deployment.name} · {format.dateTime(about.created_at)}
            </p>
          </div>
        ) : null}
      </header>
      <FormError>{log.isError ? errorText(log.error) : null}</FormError>
      {log.isPending ? <PanelSkeleton label={t("common.loading")} /> : null}
      {log.data ? (
        <ol className="flex flex-col gap-6">
          {log.data.messages.map((message, at) => (
            <Message key={message.run_id} message={message} followsUp={at > 0} />
          ))}
        </ol>
      ) : null}
    </section>
  );
}

function Question({ message }: { message: LoggedMessageResponse }) {
  const { t } = useTranslation();
  return (
    <div className="flex max-w-[85%] min-w-0 flex-col items-end gap-1 self-end">
      <span className="sr-only">{t("conversations.user")}</span>
      <p className="max-w-full rounded-panel bg-primary px-3 py-2 text-sm break-words whitespace-pre-wrap text-primary-foreground">
        {message.query}
      </p>
      {message.attachments.map((name, at) => (
        <span key={`${at}-${name}`} className="flex items-center gap-1 text-xs text-muted">
          <Paperclip size={12} aria-hidden="true" />
          {name}
        </span>
      ))}
    </div>
  );
}

function Message({ message, followsUp }: { message: LoggedMessageResponse; followsUp: boolean }) {
  const { t } = useTranslation();
  return (
    <li className="flex flex-col gap-2">
      {message.query ? <Question message={message} /> : null}
      <span className="sr-only">{t("conversations.agent")}</span>
      {message.tool_calls.map((call, at) => (
        <ToolCall key={`${at}-${call.tool}`} call={call} />
      ))}
      {message.answer ? (
        <div className="max-w-[85%] min-w-0 self-start rounded-panel bg-background px-3 py-2 text-sm">
          <ChatMarkdown content={message.answer} sources={message.sources} />
        </div>
      ) : null}
      {message.questions.length ? <AnsweredQuestions questions={message.questions} /> : null}
      <MessageSources sources={message.sources} />
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Outcome message={message} />
        {message.query ? (
          <AddToQuestionSet
            question={message.query}
            answer={
              message.status === "succeeded"
                ? withoutCitations(message.answer, message.sources)
                : ""
            }
            followsUp={followsUp}
          />
        ) : (
          <span className="text-xs text-muted">{t("conversations.posted")}</span>
        )}
      </div>
    </li>
  );
}

function ToolCall({ call }: { call: LoggedToolCallResponse }) {
  const { t } = useTranslation();
  return (
    <details className="max-w-[85%] min-w-0 rounded-control border border-border text-xs">
      <summary className="cursor-pointer px-3 py-2">
        <span className="inline-flex flex-wrap items-center gap-2 align-middle">
          <span className="font-medium">{call.label || call.tool}</span>
          <Badge tone={call.status === "succeeded" ? "success" : "danger"}>
            {t(call.status === "succeeded" ? "conversations.toolDone" : "conversations.toolFailed")}
          </Badge>
          <Took ms={call.latency_ms} />
        </span>
      </summary>
      <div className="flex flex-col gap-3 border-t border-border p-3">
        {call.label ? <code>{call.tool}</code> : null}
        {Object.keys(call.arguments).length ? (
          <section aria-label={t("conversations.arguments")}>
            <h3 className="mb-1 font-medium">{t("conversations.arguments")}</h3>
            <ArgumentList values={call.arguments} />
          </section>
        ) : null}
        {call.result || call.error_code ? (
          <section aria-label={t("conversations.result")}>
            <h3 className="mb-1 font-medium">{t("conversations.result")}</h3>
            {call.error_code ? <code className="text-danger">{call.error_code}</code> : null}
            {call.result ? (
              <pre className="max-h-64 overflow-y-auto font-mono break-words whitespace-pre-wrap">
                {call.result}
              </pre>
            ) : null}
          </section>
        ) : null}
      </div>
    </details>
  );
}

const UNFINISHED = new Set<LoggedMessageResponse["status"]>(["pending", "running", "waiting"]);

/** How the answer ended and what it cost. */
function Outcome({ message }: { message: LoggedMessageResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted tabular-nums">
      {message.status === "failed" ? (
        <Badge tone="danger">
          {t("conversations.answerFailed")}
          {message.error_code ? `: ${message.error_code}` : ""}
        </Badge>
      ) : null}
      {message.status === "stopped" ? <Badge>{t("conversations.stopped")}</Badge> : null}
      {UNFINISHED.has(message.status) ? <Badge>{t("conversations.unfinished")}</Badge> : null}
      <time dateTime={message.created_at}>{format.dateTime(message.created_at)}</time>
      {message.model_name ? <span>{message.model_name}</span> : null}
      {message.input_tokens || message.output_tokens ? (
        <span>
          {t("conversations.tokens", {
            input: format.number(message.input_tokens),
            output: format.number(message.output_tokens),
          })}
        </span>
      ) : null}
      {message.latency_ms ? <Took ms={message.latency_ms} /> : null}
    </p>
  );
}

function Took({ ms }: { ms: number }) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <span className="text-muted">
      {t("conversations.seconds", { value: format.number(Math.round(ms / 100) / 10) })}
    </span>
  );
}
