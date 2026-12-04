import type { RetrievedSource, RunStateResponse, StreamedEvent } from "@/shared/api";

export type MessageStatus = "pending" | "streaming" | "done" | "stopped" | "error";

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  status: MessageStatus;
  /** Stable code of a failed answer (`error` events, or a client-side code such as `network`). */
  errorCode?: string;
  /** Knowledge the answer drew on, from the `retrieval` event (or the run state after a lost stream). */
  sources?: RetrievedSource[];
};

export type ChatState = {
  conversationId: string | null;
  messages: ChatMessage[];
  /** The run being answered, once its `run_started` event arrived. */
  runId: string | null;
  busy: boolean;
};

export type ChatAction =
  | { type: "asked"; id: string; query: string }
  | { type: "event"; event: StreamedEvent }
  | { type: "failed"; code: string }
  | { type: "recovered"; run: RunStateResponse }
  | { type: "reset" };

export const initialChatState: ChatState = {
  conversationId: null,
  messages: [],
  runId: null,
  busy: false,
};

/** Replaces the last message, which is the answer being streamed. */
function updateAnswer(state: ChatState, change: Partial<ChatMessage>): ChatMessage[] {
  const last = state.messages.at(-1);
  if (!last || last.role !== "assistant") return state.messages;
  return [...state.messages.slice(0, -1), { ...last, ...change }];
}

function finish(state: ChatState, change: Partial<ChatMessage>): ChatState {
  return { ...state, messages: updateAnswer(state, change), runId: null, busy: false };
}

function applyEvent(state: ChatState, event: StreamedEvent): ChatState {
  switch (event.type) {
    case "run_started":
      return {
        ...state,
        conversationId: event.conversation_id,
        runId: event.run_id,
        messages: updateAnswer(state, { status: "streaming" }),
      };
    case "retrieval":
      return { ...state, messages: updateAnswer(state, { sources: event.sources }) };
    case "text_delta": {
      const text = (state.messages.at(-1)?.text ?? "") + event.text;
      return { ...state, messages: updateAnswer(state, { text, status: "streaming" }) };
    }
    case "message_end":
      return finish(state, { status: "done" });
    case "stopped":
      return finish(state, { status: "stopped" });
    case "error":
      return finish(state, { status: "error", errorCode: event.code });
    default:
      // Later phases add event types; unknown ones are ignored (docs/CHAT_STREAMING.md).
      return state;
  }
}

/** The final state of a run read back from the API after its stream was lost. */
function applyRecovered(state: ChatState, run: RunStateResponse): ChatState {
  const base = { ...state, conversationId: run.conversation_id };
  switch (run.status) {
    case "succeeded":
      return finish(base, { status: "done", text: run.answer, sources: run.sources });
    case "stopped":
      return finish(base, { status: "stopped", text: run.answer, sources: run.sources });
    case "failed":
      return finish(base, { status: "error", errorCode: run.error_code ?? "internal_error" });
    default:
      return finish(base, { status: "error", errorCode: "interrupted" });
  }
}

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case "asked":
      return {
        ...state,
        busy: true,
        runId: null,
        messages: [
          ...state.messages,
          { id: `${action.id}-q`, role: "user", text: action.query, status: "done" },
          { id: `${action.id}-a`, role: "assistant", text: "", status: "pending" },
        ],
      };
    case "event":
      return applyEvent(state, action.event);
    case "failed":
      return finish(state, { status: "error", errorCode: action.code });
    case "recovered":
      return applyRecovered(state, action.run);
    case "reset":
      return initialChatState;
  }
}
