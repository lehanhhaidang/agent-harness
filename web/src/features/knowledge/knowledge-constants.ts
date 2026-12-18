import type { DocumentResponse } from "@/shared/api";

/** Operational intervals, statuses, and fallback upload accept rules shared across the knowledge feature. */

/** Coalesces rapid checkbox toggles before auto-saving role or knowledge-base assignments. */
export const CHECKBOX_DEBOUNCE_MS = 250;

/** Polling interval while one or more documents in a knowledge base are still indexing. */
export const INDEXING_POLL_MS = 2_000;

/** How long reader availability statuses stay fresh in memory before re-probing. */
export const READER_STATUS_STALE_MS = 60_000;

/** Document statuses with a background job queued or running (keep polling). */
export const ACTIVE_DOCUMENT_STATUSES: ReadonlySet<DocumentResponse["status"]> = new Set([
  "queued",
  "parsing",
  "chunking",
  "embedding",
]);

/** Document statuses that do not need background polling (idle, finished, stopped, or failed). */
export const FINISHED_DOCUMENT_STATUSES: ReadonlySet<DocumentResponse["status"]> = new Set([
  "pending",
  "ready",
  "cancelled",
  "error",
]);

/** Fallback `accept` attribute used only until workspace upload limits finish loading. */
export const DEFAULT_ACCEPTED_EXTENSIONS = ".pdf,.docx,.xlsx,.csv,.txt,.md,.html";

/** Turns backend extension names (e.g. `["pdf", "docx"]`) into an HTML `<input accept>` list. */
export function formatAcceptedExtensions(extensions: readonly string[] | undefined): string {
  if (!extensions?.length) return DEFAULT_ACCEPTED_EXTENSIONS;
  return extensions.map((ext) => (ext.startsWith(".") ? ext : `.${ext}`)).join(",");
}
