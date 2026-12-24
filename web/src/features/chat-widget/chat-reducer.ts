import { ERROR_CODES } from "@/shared/api";
import type {
  AnsweredQuestionResponse,
  InputRequest,
  RetrievedSource,
  RunStateResponse,
  StoredMessageResponse,
  StreamedEvent,
  ToolCallSummaryResponse,
} from "@/shared/api";

/** `waiting`: the run needs someone to approve a tool call before it goes on. */
export type MessageStatus = "pending" | "streaming" | "waiting" | "done" | "stopped" | "error";

export type ToolLineStatus = "running" | "succeeded" | "failed" | "rejected" | "expired";

/** One tool call as the chat shows it. */
export type ToolLine = {
  id: string;
  tool: string;
  label: string | null;
  status: ToolLineStatus;
  /** Length of the answer's text when the call was made: the line belongs after that much text. */
  at: number;
};

/** How a request ended, as far as this chat knows. The last three end questions (spec P4-01). */
export type RequestOutcome =
  | "confirmed"
  | "cancelled"
  | "expired"
  | "decided"
  | "answered"
  | "declined"
  | "dismissed";

export type Waiting = {
  requests: InputRequest[];
  outcomes: Record<string, RequestOutcome>;
  /** Id of the `input_required` event; the run's later events follow it. Unknown after a reload. */
  eventId?: string;
};

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  status: MessageStatus;
  /** The run that answers; known once it started. */
  runId?: string;
  /** Stable code of a failed answer (`error` events, or a client-side code such as `network`). */
  errorCode?: string;
  /** Knowledge the answer cites, from the `retrieval` event (or the run state after a lost stream). */
  sources?: RetrievedSource[];
  tools?: ToolLine[];
  waiting?: Waiting;
  /** Questions the run asked and their answers, from the stored conversation. */
  questions?: AnsweredQuestionResponse[];
  /** The run goes on, but its state is asked for instead of streamed. */
  polled?: boolean;
};

/** The API refused a question before answering it (HTTP 429); the question goes back to the composer. */
export type ChatRefusal = {
  id: string;
  /** `rate_limited` or `too_many_active_runs`. */
  code: string;
  retryAfterSeconds: number;
  query: string;
};

export type ChatState = {
  conversationId: string | null;
  messages: ChatMessage[];
  /** The run being answered, once its `run_started` event arrived. A waiting run is not one. */
  runId: string | null;
  busy: boolean;
  refusal: ChatRefusal | null;
};

export type ChatAction =
  | { type: "asked"; id: string; query: string }
  | { type: "event"; event: StreamedEvent; eventId?: string }
  | { type: "failed"; code: string }
  | { type: "refused"; code: string; retryAfterSeconds: number }
  | { type: "recovered"; run: RunStateResponse }
  | { type: "polled"; run: RunStateResponse }
  | { type: "resuming"; runId: string; polled: boolean }
  | { type: "decided"; runId: string; requestId: string; outcome: RequestOutcome }
  | { type: "loaded"; conversationId: string; messages: StoredMessageResponse[] }
  | { type: "reset" };

export const initialChatState: ChatState = {
  conversationId: null,
  messages: [],
  runId: null,
  busy: false,
  refusal: null,
};

const REFUSED: Record<string, ToolLineStatus> = {
  approval_rejected: "rejected",
  approval_expired: "expired",
};

/** Drops the question and its empty answer, and keeps the question for the composer. */
function applyRefused(state: ChatState, code: string, retryAfterSeconds: number): ChatState {
  const question = state.messages.at(-2);
  const kept = question?.role === "user" ? state.messages.slice(0, -2) : state.messages;
  return {
    ...state,
    messages: kept,
    runId: null,
    busy: false,
    refusal: {
      id: question?.id ?? `${Date.now()}`,
      code,
      retryAfterSeconds,
      query: question?.role === "user" ? question.text : "",
    },
  };
}

type Change = Partial<ChatMessage> | ((message: ChatMessage) => Partial<ChatMessage>);

/**
 * Changes the answer of one run. Several may be open: one that waits for approval stays in place while the user
 * asks something else. An answer whose run has not started yet is the last message.
 */
function updateRun(state: ChatState, runId: string | null, change: Change): ChatState {
  const known = runId ? state.messages.findIndex((message) => message.runId === runId) : -1;
  const last = state.messages.at(-1);
  const unstarted = last?.role === "assistant" && !last.runId ? state.messages.length - 1 : -1;
  const index = known >= 0 ? known : unstarted;
  const message = state.messages[index];
  if (!message) return state;
  const changed = typeof change === "function" ? change(message) : change;
  const messages = state.messages.with(index, { ...message, ...changed });
  return { ...state, messages };
}

/** Ends or parks a run. The composer is freed only when it was the run being answered. */
function settle(state: ChatState, runId: string | null, change: Change): ChatState {
  const next = updateRun(state, runId, change);
  const current = state.runId === null || state.runId === runId;
  return current ? { ...next, runId: null, busy: false } : next;
}

const ENDED = { waiting: undefined, polled: false } as const;

function applyEvent(state: ChatState, event: StreamedEvent, eventId?: string): ChatState {
  const run = event.run_id;
  switch (event.type) {
    case "run_started":
      return {
        ...updateRun(state, run, { status: "streaming", runId: run }),
        conversationId: event.conversation_id,
        runId: run,
      };
    case "retrieval":
      return updateRun(state, run, { sources: event.sources });
    case "text_delta":
      return updateRun(state, run, (message) => ({
        text: message.text + event.text,
        status: "streaming",
        waiting: undefined,
      }));
    case "tool_call_started":
      return updateRun(state, run, (message) => ({
        status: "streaming",
        waiting: undefined,
        tools: [
          ...(message.tools ?? []),
          {
            id: event.call_id,
            tool: event.tool,
            label: event.label ?? null,
            status: "running",
            at: message.text.length,
          },
        ],
      }));
    case "tool_call_finished":
      return updateRun(state, run, (message) => ({
        tools: message.tools?.map((line) =>
          line.id === event.call_id && line.status === "running"
            ? { ...line, status: REFUSED[event.error_code ?? ""] ?? event.status }
            : line,
        ),
      }));
    case "input_required":
      return settle(state, run, {
        status: "waiting",
        waiting: { requests: event.requests, outcomes: {}, eventId },
      });
    case "message_end":
      return settle(state, run, { status: "done", ...ENDED });
    case "stopped":
      return settle(state, run, { status: "stopped", ...ENDED });
    case "error":
      return settle(state, run, { status: "error", errorCode: event.code, ...ENDED });
    default:
      // Later phases add event types; unknown ones are ignored (docs/CHAT_STREAMING.md).
      return state;
  }
}

/** The server counts characters as code points, JavaScript strings as UTF-16 units (an emoji is two). */
function offsetOf(text: string, codePoints: number): number {
  return Array.from(text).slice(0, codePoints).join("").length;
}

function storedLines(calls: ToolCallSummaryResponse[] | undefined, text: string): ToolLine[] {
  return (calls ?? []).map((call, index) => ({
    id: `stored-${index}`,
    tool: call.tool,
    label: call.label ?? null,
    status: call.refusal ?? call.status,
    at: offsetOf(text, call.position ?? 0),
  }));
}

/** The API lists only open requests. Those this chat knew that are gone were decided, if not here then elsewhere. */
function stillWaiting(known: Waiting | undefined, open: InputRequest[]): Waiting {
  if (!known?.requests.length) return { outcomes: {}, ...known, requests: open };
  const openIds = new Set(open.map((request) => request.request_id));
  const outcomes = { ...known.outcomes };
  for (const { request_id: id } of known.requests) {
    if (!openIds.has(id)) outcomes[id] ??= "decided";
  }
  return { ...known, outcomes };
}

/** What a stored run shows, or `undefined` while a worker still has it. */
function storedChange(run: RunStateResponse, message: ChatMessage): Partial<ChatMessage> | null {
  const kept = {
    text: run.answer,
    sources: run.sources,
    tools: storedLines(run.tool_calls, run.answer),
  };
  switch (run.status) {
    case "succeeded":
      return { ...kept, ...ENDED, status: "done" };
    case "stopped":
      return { ...kept, ...ENDED, status: "stopped" };
    case "failed":
      return {
        ...(run.error_code === ERROR_CODES.workflowFailed ? { text: run.answer } : {}),
        ...ENDED,
        status: "error",
        errorCode: run.error_code ?? "internal_error",
      };
    case "waiting":
      return {
        ...(message.waiting ? {} : kept),
        status: "waiting",
        polled: false,
        waiting: stillWaiting(message.waiting, run.input_required ?? []),
      };
    default:
      return null;
  }
}

/** The state of a run read back from the API after its stream was lost. */
function applyRecovered(state: ChatState, run: RunStateResponse): ChatState {
  const base = { ...state, conversationId: run.conversation_id };
  return settle(
    base,
    run.run_id,
    (message) =>
      storedChange(run, message) ?? { status: "error", errorCode: "interrupted", ...ENDED },
  );
}

/** The state of a run that waits, or that goes on without a stream. */
function applyPolled(state: ChatState, run: RunStateResponse): ChatState {
  return updateRun(
    state,
    run.run_id,
    (message) =>
      storedChange(run, message) ?? {
        status: "streaming",
        waiting: undefined,
        polled: true,
        text: run.answer,
        tools: storedLines(run.tool_calls, run.answer),
      },
  );
}

function applyLoaded(conversationId: string, stored: StoredMessageResponse[]): ChatState {
  const messages: ChatMessage[] = [];
  for (const turn of stored) {
    // What a background job posted answers no question.
    if (turn.query)
      messages.push({ id: `${turn.run_id}-q`, role: "user", text: turn.query, status: "done" });
    messages.push(storedAnswerBubble(turn));
  }
  const newest = stored.at(-1);
  const inFlight = newest && (newest.status === "pending" || newest.status === "running");
  return {
    conversationId,
    messages,
    runId: inFlight ? newest.run_id : null,
    busy: Boolean(inFlight),
    refusal: null,
  };
}

function storedAnswerBubble(turn: StoredMessageResponse): ChatMessage {
  const base = {
    id: `${turn.run_id}-a`,
    role: "assistant",
    runId: turn.run_id,
    text: turn.answer,
    sources: turn.sources,
    tools: storedLines(turn.tool_calls, turn.answer),
    questions: turn.questions,
  } as const;
  switch (turn.status) {
    case "succeeded":
      return { ...base, status: "done" };
    case "stopped":
      return { ...base, status: "stopped" };
    case "waiting":
      return { ...base, status: "waiting", waiting: { requests: [], outcomes: {} } };
    case "failed":
      return {
        ...base,
        // A failed workflow ends its answer with what the admin wants people to read.
        text: turn.error_code === ERROR_CODES.workflowFailed ? turn.answer : "",
        status: "error",
        errorCode: turn.error_code ?? "internal_error",
      };
    default:
      // Its stream is read again from the start, which brings the text and the tool calls.
      return {
        ...base,
        text: "",
        tools: [],
        status: turn.status === "running" ? "streaming" : "pending",
      };
  }
}

function applyDecided(
  state: ChatState,
  runId: string,
  requestId: string,
  outcome: RequestOutcome,
): ChatState {
  return updateRun(state, runId, ({ waiting }) =>
    waiting
      ? { waiting: { ...waiting, outcomes: { ...waiting.outcomes, [requestId]: outcome } } }
      : {},
  );
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "asked":
      return {
        ...state,
        busy: true,
        runId: null,
        refusal: null,
        messages: [
          ...state.messages,
          { id: `${action.id}-q`, role: "user", text: action.query, status: "done" },
          { id: `${action.id}-a`, role: "assistant", text: "", status: "pending" },
        ],
      };
    case "event":
      return applyEvent(state, action.event, action.eventId);
    case "failed":
      return settle(state, state.runId, { status: "error", errorCode: action.code });
    case "refused":
      return applyRefused(state, action.code, action.retryAfterSeconds);
    case "recovered":
      return applyRecovered(state, action.run);
    case "polled":
      return applyPolled(state, action.run);
    case "resuming":
      return updateRun(state, action.runId, {
        status: "streaming",
        waiting: undefined,
        polled: action.polled,
      });
    case "decided":
      return applyDecided(state, action.runId, action.requestId, action.outcome);
    case "loaded":
      return applyLoaded(action.conversationId, action.messages);
    case "reset":
      return initialChatState;
  }
}
