"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  type ConsoleSessionGrant,
  type InitMessage,
  MESSAGE_PREFIX,
  readHostMessage,
  safeTheme,
  type WidgetMessage,
} from "./host-messages";

/** How long to wait for the host page to answer a token or session request. */
const REQUEST_TIMEOUT_MS = 10_000;

export type HostLink = {
  /** The host page's origin, as the browser reported it; replies go only there. */
  origin: string;
  siteKey: string | null;
  signedIn: boolean;
  consoleSession: boolean;
};

export type HostBridge = {
  /** `null` until the host page's loader completes the handshake. */
  host: HostLink | null;
  /** A fresh host token from the host page, or `null` when it has none. */
  requestHostToken: () => Promise<string | null>;
  /** A console-issued widget session from the Admin UI host page, or `null`. */
  requestConsoleSession: () => Promise<ConsoleSessionGrant | null>;
  /** Asks the host page to close the chat panel. */
  close: () => void;
};

/**
 * The postMessage link with the loader on the host page. Messages are accepted
 * only from the parent window on an allowed origin (`allowSameOrigin` adds
 * `window.location.origin` for `console` deployments).
 */
export function useHostBridge(
  allowedOrigins: readonly string[] | undefined,
  allowSameOrigin = false,
): HostBridge {
  const [host, setHost] = useState<HostLink | null>(null);
  const pendingTokens = useRef(new Map<string, (token: string | null) => void>());
  const pendingSessions = useRef(new Map<string, (session: ConsoleSessionGrant | null) => void>());

  useEffect(() => {
    if (!allowedOrigins) return;
    const origins = allowSameOrigin ? [...allowedOrigins, window.location.origin] : allowedOrigins;
    function onMessage(event: MessageEvent) {
      const message = readHostMessage(event, window.parent, origins);
      if (!message) return;
      if (message.type === `${MESSAGE_PREFIX}token`) {
        pendingTokens.current.get(message.requestId)?.(message.hostToken);
        pendingTokens.current.delete(message.requestId);
        return;
      }
      if (message.type === `${MESSAGE_PREFIX}session`) {
        pendingSessions.current.get(message.requestId)?.(message.session);
        pendingSessions.current.delete(message.requestId);
        return;
      }
      applyTheme(message);
      setHost((current) =>
        current?.origin === event.origin
          ? current
          : {
              origin: event.origin,
              siteKey: message.siteKey,
              signedIn: message.signedIn,
              consoleSession: message.consoleSession,
            },
      );
      post({ type: `${MESSAGE_PREFIX}ready` }, event.origin);
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [allowedOrigins, allowSameOrigin]);

  const requestHostToken = useCallback(() => {
    if (!host?.signedIn) return Promise.resolve(null);
    return askHost(pendingTokens.current, host.origin, (requestId) => ({
      type: `${MESSAGE_PREFIX}token-request`,
      requestId,
    }));
  }, [host]);

  const requestConsoleSession = useCallback(() => {
    if (!host?.consoleSession) return Promise.resolve(null);
    return askHost(pendingSessions.current, host.origin, (requestId) => ({
      type: `${MESSAGE_PREFIX}session-request`,
      requestId,
    }));
  }, [host]);

  const close = useCallback(() => {
    if (host) post({ type: `${MESSAGE_PREFIX}close` }, host.origin);
  }, [host]);

  return { host, requestHostToken, requestConsoleSession, close };
}

function askHost<T>(
  pending: Map<string, (value: T | null) => void>,
  targetOrigin: string,
  buildMessage: (requestId: string) => WidgetMessage,
): Promise<T | null> {
  const requestId = crypto.randomUUID();
  const answer = new Promise<T | null>((resolve) => {
    pending.set(requestId, resolve);
    setTimeout(() => {
      if (pending.delete(requestId)) resolve(null);
    }, REQUEST_TIMEOUT_MS);
  });
  post(buildMessage(requestId), targetOrigin);
  return answer;
}

function post(message: WidgetMessage, targetOrigin: string) {
  window.parent.postMessage(message, targetOrigin);
}

function applyTheme(message: InitMessage) {
  for (const [name, value] of safeTheme(message.theme)) {
    document.documentElement.style.setProperty(name, value);
  }
}
