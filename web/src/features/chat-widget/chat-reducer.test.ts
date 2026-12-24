import { describe, expect, it } from "vitest";

import type { InputRequest, StreamedEvent } from "@/shared/api";

import { type ChatState, chatReducer, initialChatState } from "./chat-reducer";

const RUN = "01a238ab-0000-7000-8000-000000000001";
const CONVERSATION = "01a238ab-0000-7000-8000-000000000002";
const META = { run_id: RUN, conversation_id: CONVERSATION, created_at: "2026-12-03T00:00:00Z" };

const REQUEST = {
  request_id: "01a238ab-0000-7000-8000-000000000003",
  tool: "send_email",
  approver: "end_user",
  expires_at: "2026-12-03T00:30:00Z",
  arguments: { to: ["an@example.com"] },
} as const satisfies InputRequest;

function play(...events: StreamedEvent[]): ChatState {
  const asked = chatReducer(initialChatState, { type: "asked", id: "1", query: "Hi" });
  return events.reduce((state, event) => chatReducer(state, { type: "event", event }), asked);
}

describe("chatReducer", () => {
  it("drops a refused question, keeps it for the composer, and clears the notice on the next ask", () => {
    const refused = chatReducer(play(), {
      type: "refused",
      code: "rate_limited",
      retryAfterSeconds: 42,
    });

    expect(refused.busy).toBe(false);
    expect(refused.messages).toEqual([]);
    expect(refused.refusal).toMatchObject({
      code: "rate_limited",
      retryAfterSeconds: 42,
      query: "Hi",
    });

    const next = chatReducer(refused, { type: "asked", id: "2", query: "Hi" });
    expect(next.refusal).toBeNull();
  });

  it("adds the question and an empty answer while busy", () => {
    const state = play();

    expect(state.busy).toBe(true);
    expect(state.messages.map((message) => [message.role, message.status])).toEqual([
      ["user", "done"],
      ["assistant", "pending"],
    ]);
  });

  it("streams text into the answer and finishes on message_end", () => {
    const state = play(
      { ...META, type: "run_started" },
      { ...META, type: "text_delta", text: "Hel" },
      { ...META, type: "text_delta", text: "lo" },
      {
        ...META,
        type: "message_end",
        latency_ms: 5,
        usage: { input_tokens: 1, output_tokens: 1, cache_read_tokens: 0, cache_write_tokens: 0 },
      },
    );

    expect(state.conversationId).toBe(CONVERSATION);
    expect(state.messages.at(-1)).toMatchObject({ text: "Hello", status: "done" });
    expect(state.busy).toBe(false);
    expect(state.runId).toBeNull();
  });

  it("keeps streaming text around tool calls, which it does not show yet", () => {
    const state = play(
      { ...META, type: "run_started" },
      { ...META, type: "text_delta", text: "Checking. " },
      { ...META, type: "tool_call_started", call_id: "c1", tool: "lookup_order" },
      {
        ...META,
        type: "tool_call_finished",
        call_id: "c1",
        tool: "lookup_order",
        status: "succeeded",
      },
      { ...META, type: "text_delta", text: "It shipped." },
    );

    expect(state.messages.at(-1)).toMatchObject({
      text: "Checking. It shipped.",
      status: "streaming",
    });
    expect(state.busy).toBe(true);
  });

  it("keeps the run id while streaming, for stop and resume", () => {
    expect(play({ ...META, type: "run_started" }).runId).toBe(RUN);
  });

  it("ends with the error code of an error event", () => {
    const state = play({
      ...META,
      type: "error",
      code: "model_unavailable",
      status: 503,
      message: "x",
    });

    expect(state.messages.at(-1)).toMatchObject({
      status: "error",
      errorCode: "model_unavailable",
    });
  });

  it("keeps what a workflow said about its failure", () => {
    const state = play(
      { ...META, type: "run_started" },
      { ...META, type: "text_delta", text: "Try later." },
      { ...META, type: "error", code: "workflow_failed", status: 500, message: "Try later." },
    );
    expect(state.messages.at(-1)).toMatchObject({ status: "error", text: "Try later." });

    const stored = chatReducer(state, {
      type: "loaded",
      conversationId: CONVERSATION,
      messages: [
        {
          run_id: RUN,
          query: "Hi",
          answer: "Try later.",
          status: "failed",
          error_code: "workflow_failed",
          created_at: META.created_at,
        },
      ],
    });
    expect(stored.messages.at(-1)).toMatchObject({ status: "error", text: "Try later." });
  });

  it("keeps the text and frees the composer when the run waits for approval", () => {
    const state = play(
      { ...META, type: "run_started" },
      { ...META, type: "text_delta", text: "Let me check." },
      { ...META, type: "input_required", requests: [] },
    );

    expect(state.busy).toBe(false);
    expect(state.messages.at(-1)).toMatchObject({ status: "waiting", text: "Let me check." });
  });

  it("places each tool call after the text that came before it", () => {
    const state = play(
      { ...META, type: "run_started" },
      { ...META, type: "text_delta", text: "Looking." },
      { ...META, type: "tool_call_started", call_id: "c1", tool: "x", label: "Orders" },
      { ...META, type: "tool_call_finished", call_id: "c1", tool: "x", status: "succeeded" },
      { ...META, type: "text_delta", text: " Found." },
    );

    expect(state.messages.at(-1)).toMatchObject({
      text: "Looking. Found.",
      tools: [{ label: "Orders", status: "succeeded", at: 8 }],
    });
  });

  it("goes on in the waiting answer while another question is being answered", () => {
    const waiting = play(
      { ...META, type: "run_started" },
      { ...META, type: "text_delta", text: "Let me. " },
      { ...META, type: "input_required", requests: [REQUEST] },
    );
    const other = { ...META, run_id: "01a238ab-0000-7000-8000-000000000009" };
    const events: StreamedEvent[] = [
      { ...other, type: "run_started" },
      { ...other, type: "text_delta", text: "Second." },
      { ...META, type: "tool_call_started", call_id: "c1", tool: "send_email" },
      {
        ...META,
        type: "tool_call_finished",
        call_id: "c1",
        tool: "send_email",
        status: "failed",
        error_code: "approval_rejected",
      },
      { ...META, type: "text_delta", text: "Not sent." },
      { ...META, type: "message_end", latency_ms: 1, usage: {} },
    ];
    const state = events.reduce(
      (current, event) => chatReducer(current, { type: "event", event }),
      chatReducer(waiting, { type: "asked", id: "2", query: "And?" }),
    );

    expect(state.messages.map((m) => [m.text, m.status])).toEqual([
      ["Hi", "done"],
      ["Let me. Not sent.", "done"],
      ["And?", "done"],
      ["Second.", "streaming"],
    ]);
    expect(state.messages[1]?.tools).toMatchObject([{ status: "rejected" }]);
    expect(state.messages[1]?.waiting).toBeUndefined();
    expect([state.busy, state.runId]).toEqual([true, other.run_id]);
  });

  it("asks for the requests of a waiting answer after a reload and keeps its text", () => {
    const loaded = chatReducer(initialChatState, {
      type: "loaded",
      conversationId: CONVERSATION,
      messages: [
        {
          run_id: RUN,
          query: "Hi",
          answer: "Let me.",
          status: "waiting",
          error_code: null,
          created_at: "2026-12-06T00:00:00Z",
        },
      ],
    });
    const run = { run_id: RUN, conversation_id: CONVERSATION, error_code: null };
    const polled = chatReducer(loaded, {
      type: "polled",
      run: { ...run, status: "waiting", answer: "Let me.", input_required: [REQUEST] },
    });
    const working = chatReducer(polled, {
      type: "polled",
      run: { ...run, status: "running", answer: "Let me." },
    });

    expect(loaded.busy).toBe(false);
    expect(polled.messages[1]).toMatchObject({
      status: "waiting",
      text: "Let me.",
      waiting: { requests: [REQUEST] },
    });
    expect(working.messages[1]).toMatchObject({ status: "streaming", polled: true });
  });

  it("keeps how each request was decided while others are still open", () => {
    const second = { ...REQUEST, request_id: "second" };
    const third = { ...REQUEST, request_id: "third" };
    const waiting = play(
      { ...META, type: "run_started" },
      { ...META, type: "input_required", requests: [REQUEST, second, third] },
    );
    const decided = chatReducer(waiting, {
      type: "decided",
      runId: RUN,
      requestId: REQUEST.request_id,
      outcome: "confirmed",
    });
    const state = chatReducer(decided, {
      type: "polled",
      run: {
        run_id: RUN,
        conversation_id: CONVERSATION,
        status: "waiting",
        answer: "",
        error_code: null,
        input_required: [third],
      },
    });

    expect(state.messages.at(-1)?.waiting).toMatchObject({
      requests: [REQUEST, second, third],
      outcomes: { [REQUEST.request_id]: "confirmed", second: "decided" },
    });
  });

  it("puts the stored calls back where they were made, counting characters as the server does", () => {
    const state = chatReducer(initialChatState, {
      type: "loaded",
      conversationId: CONVERSATION,
      messages: [
        {
          run_id: RUN,
          query: "Hi",
          answer: "👍 Ok. Done.",
          status: "succeeded",
          error_code: null,
          created_at: "2026-12-06T00:00:00Z",
          tool_calls: [{ tool: "calculate", status: "succeeded", position: 5 }],
        },
      ],
    });

    const answer = state.messages[1];
    expect(answer?.text.slice(0, answer.tools?.[0]?.at)).toBe("👍 Ok.");
  });

  it("ignores event types it does not know", () => {
    const unknown = { ...META, type: "tool_call" } as unknown as StreamedEvent;

    expect(play(unknown)).toEqual(play());
  });

  it("restores a finished answer read back after the stream was lost", () => {
    const state = chatReducer(play({ ...META, type: "run_started" }), {
      type: "recovered",
      run: {
        run_id: RUN,
        conversation_id: CONVERSATION,
        status: "succeeded",
        answer: "Full answer",
        error_code: null,
      },
    });

    expect(state.messages.at(-1)).toMatchObject({ text: "Full answer", status: "done" });
    expect(state.busy).toBe(false);
  });

  it("starts over on reset", () => {
    expect(chatReducer(play(), { type: "reset" })).toEqual(initialChatState);
  });
  it("keeps the sources of a retrieval event on the answer", () => {
    const source = {
      position: 1,
      knowledge_base_id: RUN,
      document_id: null,
      document_name: "HR policy",
      segment_id: null,
      page: 2,
      score: 0.8,
      excerpt: "Twelve days of leave.",
    };
    const state = play(
      { ...META, type: "run_started" },
      { ...META, type: "retrieval", sources: [source] },
      { ...META, type: "text_delta", text: "12 days" },
    );

    expect(state.messages.at(-1)?.sources).toEqual([source]);
    expect(state.messages.at(-1)?.text).toBe("12 days");
  });

  it("loads past turns and marks an in-flight turn as busy for stream resume", () => {
    const doneState = chatReducer(initialChatState, {
      type: "loaded",
      conversationId: CONVERSATION,
      messages: [
        {
          run_id: RUN,
          query: "What is leave?",
          answer: "12 days.",
          status: "succeeded",
          error_code: null,
          sources: [],
          created_at: "2026-12-06T00:00:00Z",
        },
      ],
    });
    expect(doneState.conversationId).toBe(CONVERSATION);
    expect(doneState.busy).toBe(false);
    expect(doneState.messages.map((m) => [m.role, m.text, m.status])).toEqual([
      ["user", "What is leave?", "done"],
      ["assistant", "12 days.", "done"],
    ]);

    const runningState = chatReducer(initialChatState, {
      type: "loaded",
      conversationId: CONVERSATION,
      messages: [
        {
          run_id: RUN,
          query: "Still answering?",
          answer: "",
          status: "running",
          error_code: null,
          sources: [],
          created_at: "2026-12-06T00:00:00Z",
        },
      ],
    });
    expect(runningState.busy).toBe(true);
    expect(runningState.runId).toBe(RUN);
  });
});

it("shows what a background job posted without a question", () => {
  const { messages } = chatReducer(initialChatState, {
    type: "loaded",
    conversationId: CONVERSATION,
    messages: [
      {
        run_id: RUN,
        query: "",
        answer: "Refund ready.",
        status: "succeeded",
        error_code: null,
        created_at: "2026-12-06T00:00:00Z",
      },
    ],
  });

  expect(messages.map((m) => [m.role, m.text])).toEqual([["assistant", "Refund ready."]]);
});
