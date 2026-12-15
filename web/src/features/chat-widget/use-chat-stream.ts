"use client";

import { useEffect, useReducer, useRef } from "react";

import {
  answerInputRequest,
  type ApprovalDecision,
  chat,
  confirmToolCall,
  getRun,
  HTTP_CONFLICT,
  HTTP_FORBIDDEN,
  HTTP_TOO_MANY_REQUESTS,
  HTTP_UNAUTHORIZED,
  type InputAction,
  resumeEvents,
  stopRun,
  type StoredMessageResponse,
  type StreamedEvent,
  widgetClient,
} from "@/shared/api";

import { chatReducer, initialChatState, type RequestOutcome } from "./chat-reducer";
import { type AnswerSource, type SseHandlers, streamAnswer } from "./run-stream";
import { useWaitingRuns } from "./use-waiting-runs";
import type { AnswerContent, AnswerResult } from "./question-card";
import { answerProblem, OUTCOME_OF_ACTION, outcomeOf } from "./request-outcomes";
import type { DecisionResult } from "./waiting-requests";

/** Client-side error codes, next to the server's `error` event codes. */
export const NETWORK_ERROR = "network";

type Refusal = { code: string; retryAfterSeconds: number };

/**
 * The generated SSE client reports only the status of a refused request, so this `fetch` reads the
 * code and `Retry-After` of a `429` before the client discards the response.
 */
function fetchNotingRefusal(onRefused: (refusal: Refusal) => void): typeof fetch {
  return async (input, init) => {
    const response = await globalThis.fetch(input, init);
    if (response.status === HTTP_TOO_MANY_REQUESTS) {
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
  run: { id: string; after?: string },
  signal: AbortSignal,
): AnswerSource {
  const base = answerSource(auth, { query: "", conversationId: null }, signal);
  return { ...base, start: base.resume(run.id, run.after) };
}

/**
 * One conversation with the chat API over SSE: ask, stream the answer,
 * reload past conversations (resuming any in-flight run), and stop.
 *
 * An answer that waits for approval keeps its place while the user asks something else. Its run is followed on
 * its own once it goes on: over the same event stream when the last event is known, otherwise by asking for its
 * stored state.
 */
export function useChatStream(auth: ChatAuth, onActivity?: () => void) {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const abort = useRef<AbortController | null>(null);
  const followed = useRef(new Map<string, AbortController>());
  useWaitingRuns(state.messages, (runId) => void checkRun(runId));

  useEffect(() => {
    const following = followed.current;
    return () => {
      abort.current?.abort();
      for (const controller of following.values()) controller.abort();
    };
  }, []);

  function leaveConversation() {
    abort.current?.abort();
    for (const controller of followed.current.values()) controller.abort();
    followed.current.clear();
  }

  /** Repeats a call once with a new token when the API refused the current one. */
  async function authorized<T extends { response?: Response }>(
    call: (token: string | undefined) => Promise<T>,
  ): Promise<T> {
    const result = await call(auth.token());
    return result.response?.status === HTTP_UNAUTHORIZED ? call(await auth.renew()) : result;
  }

  /** Reads the events of a run that goes on after its approval. */
  async function followRun(runId: string, after: string) {
    if (followed.current.has(runId)) return;
    const controller = new AbortController();
    followed.current.set(runId, controller);
    dispatch({ type: "resuming", runId, polled: false });
    const aborted = () => controller.signal.aborted;
    const result = await streamAnswer(
      resumeOnlySource(auth.token(), { id: runId, after }, controller.signal),
      (event, eventId) => dispatch({ type: "event", event, eventId }),
      aborted,
    ).catch(() => ({ kind: "failed" }) as const);
    if (aborted()) return;
    followed.current.delete(runId);
    if (result.kind !== "streamed") dispatch({ type: "resuming", runId, polled: true });
    onActivity?.();
  }

  /** Asks how far a run is that waits for a decision, and goes on with it when it was decided. */
  async function checkRun(runId: string) {
    const message = state.messages.find((m) => m.runId === runId);
    const conversation = state.conversationId;
    try {
      const { data: run } = await authorized((token) =>
        getRun({ client: widgetClient, auth: token, path: { run_id: runId } }),
      );
      if (!run || run.conversation_id !== conversation) return;
      const goesOn =
        run.status === "running" || (run.status === "waiting" && !run.input_required?.length);
      const after = message?.waiting?.eventId;
      if (goesOn && after) void followRun(runId, after);
      else if (!followed.current.has(runId)) dispatch({ type: "polled", run });
    } catch {
      // The next check tries again.
    }
  }

  /** The person chatting confirms or cancels a tool call of their own run. */
  async function decide(
    runId: string,
    requestId: string,
    decision: ApprovalDecision,
  ): Promise<DecisionResult> {
    const result = await authorized((token) =>
      confirmToolCall({
        client: widgetClient,
        auth: token,
        path: { run_id: runId, request_id: requestId },
        body: { decision },
      }),
    ).catch(() => null);
    const status = result?.response?.status;
    if (status === HTTP_FORBIDDEN) return "not_approver";
    if (!result?.data && status !== HTTP_CONFLICT) return "failed";
    const chosen = decision === "approve" ? "confirmed" : "cancelled";
    const outcome = result?.data ? chosen : outcomeOf(result?.error);
    dispatch({ type: "decided", runId, requestId, outcome });
    void checkRun(runId);
    return "ok";
  }

  /** The person chatting answers what their own run asks (spec P4-01). Secret values go to the API only. */
  async function answer(
    runId: string,
    requestId: string,
    action: InputAction,
    content?: AnswerContent,
  ): Promise<AnswerResult> {
    const result = await authorized((token) =>
      answerInputRequest({
        client: widgetClient,
        auth: token,
        path: { run_id: runId, request_id: requestId },
        body: { action, content: content ?? null },
      }),
    ).catch(() => null);
    const status = result?.response?.status;
    if (!result?.data && status !== HTTP_CONFLICT) return answerProblem(status, result?.error);
    const outcome = result?.data ? OUTCOME_OF_ACTION[action] : outcomeOf(result?.error);
    dispatch({ type: "decided", runId, requestId, outcome });
    void checkRun(runId);
    return "ok";
  }

  async function runWithSource(
    buildSource: (token: string | undefined, signal: AbortSignal) => AnswerSource,
    refused: () => Refusal | undefined = () => undefined,
  ) {
    const controller = new AbortController();
    abort.current = controller;
    const onEvent = (event: StreamedEvent, eventId?: string) =>
      dispatch({ type: "event", event, eventId });
    const aborted = () => controller.signal.aborted;

    try {
      let result = await streamAnswer(
        buildSource(auth.token(), controller.signal),
        onEvent,
        aborted,
      );
      if (result.kind === "failed" && result.status === HTTP_UNAUTHORIZED) {
        const renewed = await auth.renew();
        result = await streamAnswer(buildSource(renewed, controller.signal), onEvent, aborted);
      }
      const refusal = refused();
      if (result.kind === "recovered") dispatch({ type: "recovered", run: result.run });
      else if (result.kind === "failed" && result.status === HTTP_TOO_MANY_REQUESTS && refusal) {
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
    leaveConversation();
    dispatch({ type: "loaded", conversationId, messages });
    const newest = messages.at(-1);
    if (newest && (newest.status === "pending" || newest.status === "running")) {
      void runWithSource((token, signal) => resumeOnlySource(token, { id: newest.run_id }, signal));
    }
  }

  function stop() {
    if (!state.runId) return;
    void stopRun({ client: widgetClient, auth: auth.token(), path: { run_id: state.runId } });
  }

  function reset() {
    leaveConversation();
    dispatch({ type: "reset" });
  }

  return { state, ask, decide, answer, loadConversation, stop, reset };
}
