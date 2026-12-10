import { type RunStateResponse, type StreamedEvent, zStreamedEvent } from "@/shared/api";
import type { ServerSentEventsResult } from "@/shared/api/generated/client";
import type { StreamEvent } from "@/shared/api/generated/core/serverSentEvents.gen";

/** `input_required` is not the end of the run, but the stream stops there until someone decides. */
const TERMINAL = new Set(["message_end", "error", "stopped", "input_required"]);
/** How many times a dropped stream is resumed before reading the stored result. */
export const MAX_RESUMES = 3;

export type SseHandlers = {
  onSseEvent: (event: StreamEvent<unknown>) => void;
  onSseError: (error: unknown) => void;
};

/** Opens one SSE response with the given handlers (the generated `chat` or `resumeEvents`). */
export type OpenStream = (handlers: SseHandlers) => Promise<ServerSentEventsResult<unknown>>;

/** Gets every known event with its id, which resumes the stream after it. */
export type OnEvent = (event: StreamedEvent, eventId?: string) => void;

export type StreamOutcome = {
  terminal: boolean;
  runId?: string;
  lastEventId?: string;
  /** HTTP status when the request itself failed. */
  status?: number;
};

/** The generated SSE client reports a failed request only as `SSE failed: <status> …`. */
function failedStatus(error: unknown): number | undefined {
  const match = error instanceof Error ? /SSE failed: (\d{3})/.exec(error.message) : null;
  return match ? Number(match[1]) : undefined;
}

/**
 * Reads one event stream to its end. `ping` frames and event types this
 * client does not know are skipped; every known event goes to `onEvent`.
 */
export async function readEvents(open: OpenStream, onEvent: OnEvent): Promise<StreamOutcome> {
  const outcome: StreamOutcome = { terminal: false };
  const { stream } = await open({
    onSseEvent: (raw) => {
      if (raw.id) outcome.lastEventId = raw.id;
      const parsed = zStreamedEvent.safeParse(raw.data);
      if (!parsed.success) return;
      outcome.runId = parsed.data.run_id;
      outcome.terminal ||= TERMINAL.has(parsed.data.type);
      onEvent(parsed.data, raw.id);
    },
    onSseError: (error) => {
      outcome.status = failedStatus(error);
    },
  });
  for await (const _ of stream) {
    // Events are handled in `onSseEvent`, which also sees each event's id.
  }
  return outcome;
}

export type AnswerSource = {
  /** Starts the run (`POST /chat`). */
  start: OpenStream;
  /** Resumes a run's events after `lastEventId`. */
  resume: (runId: string, lastEventId: string | undefined) => OpenStream;
  /** The stored state of a run, or `undefined` when it cannot be read. */
  readRun: (runId: string) => Promise<RunStateResponse | undefined>;
};

export type AnswerResult =
  | { kind: "streamed" }
  | { kind: "recovered"; run: RunStateResponse }
  | { kind: "failed"; status?: number };

/**
 * Streams one answer: start the run, resume it from the last event id when
 * the connection drops, and read the stored result when the stream is gone.
 */
export async function streamAnswer(
  source: AnswerSource,
  onEvent: OnEvent,
  aborted: () => boolean,
): Promise<AnswerResult> {
  let outcome = await readEvents(source.start, onEvent);
  for (let attempt = 0; attempt < MAX_RESUMES; attempt++) {
    if (outcome.terminal || !outcome.runId || aborted()) break;
    const next = await readEvents(source.resume(outcome.runId, outcome.lastEventId), onEvent);
    outcome = {
      ...next,
      runId: next.runId ?? outcome.runId,
      lastEventId: next.lastEventId ?? outcome.lastEventId,
    };
  }
  if (outcome.terminal || aborted()) return { kind: "streamed" };
  if (!outcome.runId) return { kind: "failed", status: outcome.status };
  const run = await source.readRun(outcome.runId);
  return run ? { kind: "recovered", run } : { kind: "failed", status: outcome.status };
}
