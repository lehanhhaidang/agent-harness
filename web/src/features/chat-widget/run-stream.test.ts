import { describe, expect, it, vi } from "vitest";

import type { RunStateResponse, StreamedEvent } from "@/shared/api";

import { type AnswerSource, type OpenStream, streamAnswer } from "./run-stream";

const RUN = "01a238ab-0000-7000-8000-000000000001";
const CONVERSATION = "01a238ab-0000-7000-8000-000000000002";
const META = { run_id: RUN, conversation_id: CONVERSATION, created_at: "2026-12-03T00:00:00Z" };
type Frame = { id?: string; data: unknown };

/** A fake SSE response that replays frames, then ends or fails. */
function fakeStream(frames: Frame[], failure?: Error): OpenStream {
  return async (handlers) => ({
    stream: (async function* () {
      for (const frame of frames) {
        handlers.onSseEvent({ data: frame.data, id: frame.id });
        yield frame.data;
      }
      if (failure) handlers.onSseError(failure);
    })(),
  });
}

const ping: Frame = { data: {} };
const started: Frame = { id: "1-0", data: { ...META, type: "run_started" } };
const delta = (id: string, text: string): Frame => ({
  id,
  data: { ...META, type: "text_delta", text },
});
const end: Frame = {
  id: "9-0",
  data: {
    ...META,
    type: "message_end",
    latency_ms: 1,
    usage: { input_tokens: 1, output_tokens: 1, cache_read_tokens: 0, cache_write_tokens: 0 },
  },
};

function source(overrides: Partial<AnswerSource>): AnswerSource {
  return {
    start: fakeStream([]),
    resume: () => fakeStream([]),
    readRun: async () => undefined,
    ...overrides,
  };
}

async function collect(answerSource: AnswerSource) {
  const events: StreamedEvent[] = [];
  const result = await streamAnswer(
    answerSource,
    (event) => events.push(event),
    () => false,
  );
  return { result, types: events.map((event) => event.type) };
}

describe("streamAnswer", () => {
  it("skips pings and ends at the terminal event", async () => {
    const { result, types } = await collect(
      source({ start: fakeStream([ping, started, delta("2-0", "Hi"), end]) }),
    );

    expect(result).toEqual({ kind: "streamed" });
    expect(types).toEqual(["run_started", "text_delta", "message_end"]);
  });

  it("does not reconnect while the run waits for a decision", async () => {
    const waiting: Frame = { id: "3-0", data: { ...META, type: "input_required", requests: [] } };
    const resume = vi.fn<() => OpenStream>(() => fakeStream([]));

    const { result } = await collect(source({ start: fakeStream([started, waiting]), resume }));

    expect(result).toEqual({ kind: "streamed" });
    expect(resume).not.toHaveBeenCalled();
  });

  it("resumes a dropped stream after the last event id", async () => {
    const resume = vi.fn<AnswerSource["resume"]>(() => fakeStream([ping, delta("3-0", "!"), end]));

    const { result, types } = await collect(
      source({ start: fakeStream([started, delta("2-0", "Hi")]), resume }),
    );

    expect(resume).toHaveBeenCalledWith(RUN, "2-0");
    expect(result.kind).toBe("streamed");
    expect(types).toEqual(["run_started", "text_delta", "text_delta", "message_end"]);
  });

  it("reads the stored answer when the stream cannot be resumed", async () => {
    const run: RunStateResponse = {
      run_id: RUN,
      conversation_id: CONVERSATION,
      status: "succeeded",
      answer: "Hi!",
      error_code: null,
    };

    const { result } = await collect(
      source({ start: fakeStream([started]), readRun: async () => run }),
    );

    expect(result).toEqual({ kind: "recovered", run });
  });

  it("reports the HTTP status when the run never started", async () => {
    const { result } = await collect(
      source({ start: fakeStream([], new Error("SSE failed: 401 Unauthorized")) }),
    );

    expect(result).toEqual({ kind: "failed", status: 401 });
  });
});
