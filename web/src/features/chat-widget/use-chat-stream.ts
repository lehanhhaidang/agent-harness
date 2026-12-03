"use client";

import { useEffect, useReducer, useRef } from "react";

import {
  chat,
  getRun,
  resumeEvents,
  stopRun,
  type StreamedEvent,
  widgetClient,
} from "@/shared/api";

import { chatReducer, initialChatState } from "./chat-reducer";
import { type AnswerSource, type SseHandlers, streamAnswer } from "./run-stream";

/** Client-side error codes, next to the server's `error` event codes. */
export const NETWORK_ERROR = "network";
const UNAUTHORIZED = 401;

/** Each request opens at most one connection; `streamAnswer` decides on retries. */
const SINGLE_ATTEMPT = { sseMaxRetryAttempts: 1, sseDefaultRetryDelay: 0 } as const;

type Auth = {
  /** The current widget token. */
  token: () => string | undefined;
  /** A new widget token after the API refused the current one. */
  renew: () => Promise<string | undefined>;
};

function answerSource(
  auth: string | undefined,
  request: { query: string; conversationId: string | null },
  signal: AbortSignal,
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

/**
 * One conversation with the chat API over SSE: ask, stream the answer
 * (pings, every event type, resume after a dropped connection), and stop.
 */
export function useChatStream(auth: Auth) {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => () => abort.current?.abort(), []);

  async function ask(query: string) {
    const controller = new AbortController();
    abort.current = controller;
    dispatch({ type: "asked", id: crypto.randomUUID(), query });
    const request = { query, conversationId: state.conversationId };
    const onEvent = (event: StreamedEvent) => dispatch({ type: "event", event });
    const aborted = () => controller.signal.aborted;

    try {
      let result = await streamAnswer(
        answerSource(auth.token(), request, controller.signal),
        onEvent,
        aborted,
      );
      if (result.kind === "failed" && result.status === UNAUTHORIZED) {
        const renewed = await auth.renew();
        result = await streamAnswer(
          answerSource(renewed, request, controller.signal),
          onEvent,
          aborted,
        );
      }
      if (result.kind === "recovered") dispatch({ type: "recovered", run: result.run });
      if (result.kind === "failed") dispatch({ type: "failed", code: NETWORK_ERROR });
    } catch {
      if (!aborted()) dispatch({ type: "failed", code: NETWORK_ERROR });
    }
  }

  function stop() {
    if (!state.runId) return;
    // The stream then ends with a `stopped` event.
    void stopRun({ client: widgetClient, auth: auth.token(), path: { run_id: state.runId } });
  }

  function reset() {
    abort.current?.abort();
    dispatch({ type: "reset" });
  }

  return { state, ask: (query: string) => void ask(query), stop, reset };
}
