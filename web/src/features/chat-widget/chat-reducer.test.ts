import { describe, expect, it } from "vitest";

import type { StreamedEvent } from "@/shared/api";

import { type ChatState, chatReducer, initialChatState } from "./chat-reducer";

const RUN = "01a238ab-0000-7000-8000-000000000001";
const CONVERSATION = "01a238ab-0000-7000-8000-000000000002";
const META = { run_id: RUN, conversation_id: CONVERSATION, created_at: "2026-12-03T00:00:00Z" };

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

  it("keeps the text and frees the composer when the run waits for approval", () => {
    const state = play(
      { ...META, type: "run_started" },
      { ...META, type: "text_delta", text: "Let me check." },
      { ...META, type: "input_required", requests: [] },
    );

    expect(state.busy).toBe(false);
    expect(state.messages.at(-1)).toMatchObject({ status: "done", text: "Let me check." });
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
