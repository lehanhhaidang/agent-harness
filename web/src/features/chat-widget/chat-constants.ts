/**
 * Operational limits, timeouts, and animation tuning for the chat widget feature.
 * Kept in one feature-scoped module (colocation) rather than a global dumping ground.
 */

/** Prefix carried by every postMessage event between the widget iframe and host loader (`public/embed.js`). */
export const MESSAGE_PREFIX = "harness:";

/** How long to wait for the host page to answer a token or console-session handshake request. */
export const HOST_REQUEST_TIMEOUT_MS = 10_000;

/** Maximum question length accepted by the chat backend. */
export const MAX_QUESTION_LENGTH = 8000;

/** How many times a dropped SSE stream is resumed before falling back to stored run state. */
export const MAX_RESUMES = 3;

/** Distance from bottom within which the message list stays pinned while new tokens stream in. */
export const AUTO_SCROLL_THRESHOLD_PX = 64;

/** Animation frames taken for `useStreamedText` to catch up to a bursty SSE `text_delta` chunk (~100ms at 60fps). */
export const STREAM_CATCH_UP_FRAMES = 6;

/** Stagger delays for the three bouncing dots shown while waiting for the first token. */
export const THINKING_DOT_DELAYS = ["0ms", "150ms", "300ms"] as const;

/** Polling interval while a run waits for human approval (requests may wait for hours). */
export const WAITING_POLL_MS = 10_000;

/** Polling interval for an active run whose SSE stream was lost and is being tracked by state polling. */
export const WORKING_POLL_MS = 2_000;

/** Maximum duration to keep polling an open run before pausing until the conversation is reopened. */
export const POLL_FOR_MS = 30 * 60_000;
