"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import {
  type InitMessage,
  MESSAGE_PREFIX,
  readHostMessage,
  safeTheme,
  type WidgetMessage,
} from "./host-messages";

/** How long to wait for the host page to answer a token request. */
const TOKEN_TIMEOUT_MS = 10_000;

export type HostLink = {
  /** The host page's origin, as the browser reported it; replies go only there. */
  origin: string;
  siteKey: string | null;
  signedIn: boolean;
};

export type HostBridge = {
  /** `null` until the host page's loader completes the handshake. */
  host: HostLink | null;
  /** A fresh host token from the host page, or `null` when it has none. */
  requestHostToken: () => Promise<string | null>;
  /** Asks the host page to close the chat panel. */
  close: () => void;
};

/**
 * The postMessage link with the loader on the host page. Messages are accepted
 * only from the parent window on an allowed origin (`allowedOrigins` comes
 * from the app's embed settings; until it is known nothing is accepted).
 */
export function useHostBridge(allowedOrigins: readonly string[] | undefined): HostBridge {
  const [host, setHost] = useState<HostLink | null>(null);
  const pendingTokens = useRef(new Map<string, (token: string | null) => void>());

  useEffect(() => {
    if (!allowedOrigins) return;
    function onMessage(event: MessageEvent) {
      const message = readHostMessage(event, window.parent, allowedOrigins ?? []);
      if (!message) return;
      if (message.type === `${MESSAGE_PREFIX}token`) {
        pendingTokens.current.get(message.requestId)?.(message.hostToken);
        pendingTokens.current.delete(message.requestId);
        return;
      }
      applyTheme(message);
      setHost((current) =>
        current?.origin === event.origin
          ? current
          : { origin: event.origin, siteKey: message.siteKey, signedIn: message.signedIn },
      );
      post({ type: `${MESSAGE_PREFIX}ready` }, event.origin);
    }
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [allowedOrigins]);

  const requestHostToken = useCallback(() => {
    if (!host?.signedIn) return Promise.resolve(null);
    const requestId = crypto.randomUUID();
    const answer = new Promise<string | null>((resolve) => {
      pendingTokens.current.set(requestId, resolve);
      setTimeout(() => {
        if (pendingTokens.current.delete(requestId)) resolve(null);
      }, TOKEN_TIMEOUT_MS);
    });
    post({ type: `${MESSAGE_PREFIX}token-request`, requestId }, host.origin);
    return answer;
  }, [host]);

  const close = useCallback(() => {
    if (host) post({ type: `${MESSAGE_PREFIX}close` }, host.origin);
  }, [host]);

  return { host, requestHostToken, close };
}

function post(message: WidgetMessage, targetOrigin: string) {
  window.parent.postMessage(message, targetOrigin);
}

function applyTheme(message: InitMessage) {
  for (const [name, value] of safeTheme(message.theme)) {
    document.documentElement.style.setProperty(name, value);
  }
}
