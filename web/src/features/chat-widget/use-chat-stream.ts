"use client";

import { useEffect, useReducer, useRef } from "react";

import {
  chat,
  getRun,
  resumeEvents,
  stopRun,
  type StoredMessageResponse,
  type StreamedEvent,
  widgetClient,
} from "@/shared/api";

import { chatReducer, initialChatState } from "./chat-reducer";
import { type AnswerSource, type SseHandlers, streamAnswer } from "./run-stream";

/** Client-side error codes, next to the server's `error` event codes. */
export const NETWORK_ERROR = "network";
const UNAUTHORIZED = 401;
const TOO_MANY_REQUESTS = 429;

type Refusal = { code: string; retryAfterSeconds: number };

/**
 * The generated SSE client reports only the status of a refused request, so this `fetch` reads the
 * code and `Retry-After` of a `429` before the client discards the response.
 */
function fetchNotingRefusal(onRefused: (refusal: Refusal) => void): typeof fetch {
  return async (input, init) => {
    const response = await globalThis.fetch(input, init);
    if (response.status === TOO_MANY_REQUESTS) {
      const body = (await response
        .clone()
        .json()
        .catch(() => ({}))) as { code?: unknown };
      const retryAfter = Number(response.headers.get("Retry-After"));
      onRefused({
        code: typeof body.code === "string" ? body.code : "rate_limited",
        retryAfterSeconds: Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : 1,
      });
    }
    return response;
  };
}

/** Each request opens at most one connection; `streamAnswer` decides on retries. */
const SINGLE_ATTEMPT = { sseMaxRetryAttempts: 1, sseDefaultRetryDelay: 0 } as const;

export type ChatAuth = {
  /** The current widget token. */
  token: () => string | undefined;
  /** A new widget token after the API refused the current one. */
  renew: () => Promise<string | undefined>;
};

function answerSource(
  auth: string | undefined,
  request: { query: string; conversationId: string | null },
  signal: AbortSignal,
  onRefused: (refusal: Refusal) => void = () => {},
): AnswerSource {
  // Events are validated per frame in `readEvents`, which skips pings and unknown types;
  // the generated whole-response validator would reject them instead.
  const common = {
    client: widgetClient,
    auth,
    signal,
    responseValidator: undefined,
    ...SINGLE_ATTEMPT,
  };
  return {
    start: (handlers: SseHandlers) =>
      chat({
        ...common,
        ...handlers,
        fetch: fetchNotingRefusal(onRefused),
        body: { query: request.query, conversation_id: request.conversationId },
      }),
    resume: (runId, lastEventId) => (handlers: SseHandlers) =>
      resumeEvents({
        ...common,
        ...handlers,
        path: { run_id: runId },
        headers: lastEventId ? { "Last-Event-ID": lastEventId } : undefined,
      }),
    readRun: async (runId) =>
      (await getRun({ client: widgetClient, auth, path: { run_id: runId }, signal })).data,
  };
}

function resumeOnlySource(
  auth: string | undefined,
  runId: string,
  signal: AbortSignal,
): AnswerSource {
  const base = answerSource(auth, { query: "", conversationId: null }, signal);
  return { ...base, start: base.resume(runId, undefined) };
}

/**
 * One conversation with the chat API over SSE: ask, stream the answer,
 * reload past conversations (resuming any in-flight run), and stop.
 */
export function useChatStream(auth: ChatAuth, onActivity?: () => void) {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => () => abort.current?.abort(), []);

  async function runWithSource(
    buildSource: (token: string | undefined, signal: AbortSignal) => AnswerSource,
    refused: () => Refusal | undefined = () => undefined,
  ) {
    const controller = new AbortController();
    abort.current = controller;
    const onEvent = (event: StreamedEvent) => dispatch({ type: "event", event });
    const aborted = () => controller.signal.aborted;

    try {
      let result = await streamAnswer(
        buildSource(auth.token(), controller.signal),
        onEvent,
        aborted,
      );
      if (result.kind === "failed" && result.status === UNAUTHORIZED) {
        const renewed = await auth.renew();
        result = await streamAnswer(buildSource(renewed, controller.signal), onEvent, aborted);
      }
      const refusal = refused();
      if (result.kind === "recovered") dispatch({ type: "recovered", run: result.run });
      else if (result.kind === "failed" && result.status === TOO_MANY_REQUESTS && refusal) {
        dispatch({ type: "refused", ...refusal });
      } else if (result.kind === "failed") dispatch({ type: "failed", code: NETWORK_ERROR });
    } catch {
      if (!aborted()) dispatch({ type: "failed", code: NETWORK_ERROR });
    } finally {
      if (!aborted()) onActivity?.();
    }
  }

  function ask(query: string) {
    dispatch({ type: "asked", id: crypto.randomUUID(), query });
    const request = { query, conversationId: state.conversationId };
    let refusal: Refusal | undefined;
    void runWithSource(
      (token, signal) =>
        answerSource(token, request, signal, (noted) => {
          refusal = noted;
        }),
      () => refusal,
    );
  }

  function loadConversation(conversationId: string, messages: StoredMessageResponse[]) {
    abort.current?.abort();
    dispatch({ type: "loaded", conversationId, messages });
    const newest = messages.at(-1);
    if (newest && (newest.status === "pending" || newest.status === "running")) {
      void runWithSource((token, signal) => resumeOnlySource(token, newest.run_id, signal));
    }
  }

  function stop() {
    if (!state.runId) return;
    void stopRun({ client: widgetClient, auth: auth.token(), path: { run_id: state.runId } });
  }

  function reset() {
    abort.current?.abort();
    dispatch({ type: "reset" });
  }

  return { state, ask, loadConversation, stop, reset };
}
