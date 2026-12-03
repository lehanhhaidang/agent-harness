import { z } from "zod";

/**
 * The postMessage protocol between the widget and the loader on the host page
 * (public/embed.js, docs/WIDGET_EMBED.md). Every type carries this prefix.
 */
export const MESSAGE_PREFIX = "harness:";

/** CSS variables the host may set; anything else in `theme` is dropped. */
const THEME_VARIABLE = /^--(color|radius)-[a-z0-9-]{1,40}$/;
const THEME_VALUE = /^[^;{}<>\\]{1,100}$/;

const initMessage = z.object({
  type: z.literal(`${MESSAGE_PREFIX}init`),
  siteKey: z.string().min(1).max(64).nullable(),
  signedIn: z.boolean(),
  theme: z.record(z.string(), z.string()).default({}),
});

const tokenMessage = z.object({
  type: z.literal(`${MESSAGE_PREFIX}token`),
  requestId: z.string().min(1).max(64),
  hostToken: z.string().min(1).max(8192).nullable(),
});

const hostMessage = z.discriminatedUnion("type", [initMessage, tokenMessage]);

export type InitMessage = z.infer<typeof initMessage>;
export type TokenMessage = z.infer<typeof tokenMessage>;
export type HostMessage = z.infer<typeof hostMessage>;

/** What the widget may send to the host page. */
export type WidgetMessage =
  | { type: `${typeof MESSAGE_PREFIX}ready` }
  | { type: `${typeof MESSAGE_PREFIX}close` }
  | { type: `${typeof MESSAGE_PREFIX}token-request`; requestId: string };

/**
 * Accepts a message only from the parent window, from an allowed origin, with
 * an allowlisted type and a valid payload. Returns `null` for anything else.
 */
export function readHostMessage(
  event: Pick<MessageEvent, "data" | "origin" | "source">,
  parent: unknown,
  allowedOrigins: readonly string[],
): HostMessage | null {
  if (event.source !== parent || !allowedOrigins.includes(event.origin)) return null;
  const parsed = hostMessage.safeParse(event.data);
  return parsed.success ? parsed.data : null;
}

/** The theme entries that are allowed CSS variables with harmless values. */
export function safeTheme(theme: Record<string, string>): Array<[string, string]> {
  return Object.entries(theme).filter(
    ([name, value]) => THEME_VARIABLE.test(name) && THEME_VALUE.test(value),
  );
}
