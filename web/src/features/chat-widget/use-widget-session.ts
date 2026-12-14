"use client";

import { useQuery } from "@tanstack/react-query";

import {
  type EmbedSettingsResponse,
  getEmbedSettings,
  startAnonymousSession,
  startHostSession,
  widgetClient,
} from "@/shared/api";

import type { ConsoleSessionGrant } from "./host-messages";
import type { HostLink } from "./use-host-bridge";

/** Renew the widget token this long before it expires. */
const RENEW_BEFORE_SECONDS = 60;
const SESSION_ID_KEY = "harness-chat-session";
/** The key before the project was renamed; read once so returning visitors keep their history. */
const OLD_SESSION_ID_KEY = "harness-chat-session";

/** Neither sign-in path is open to this visitor. Carries a code like API errors do. */
class SignInRequiredError extends Error {
  readonly code = "sign_in_required";
}

export function useEmbedSettings(appCode: string) {
  return useQuery({
    queryKey: ["widget", "embed-settings", appCode],
    queryFn: async () =>
      (
        await getEmbedSettings({
          client: widgetClient,
          path: { app_code: appCode },
          throwOnError: true,
        })
      ).data,
    staleTime: Number.POSITIVE_INFINITY,
    retry: false,
  });
}

/** A random id for this browser, kept so an anonymous visitor stays the same end user. */
function anonymousSessionId(): string {
  try {
    const stored = localStorage.getItem(SESSION_ID_KEY) ?? localStorage.getItem(OLD_SESSION_ID_KEY);
    if (stored) {
      localStorage.setItem(SESSION_ID_KEY, stored);
      return stored;
    }
    const created = crypto.randomUUID();
    localStorage.setItem(SESSION_ID_KEY, created);
    return created;
  } catch {
    // Storage can be blocked in third-party frames; the visitor is then new on each load.
    return crypto.randomUUID();
  }
}

type Admission = {
  appCode: string;
  host: HostLink;
  settings: EmbedSettingsResponse;
  requestHostToken: () => Promise<string | null>;
  requestConsoleSession: () => Promise<ConsoleSessionGrant | null>;
};

async function admit({
  appCode,
  host,
  settings,
  requestHostToken,
  requestConsoleSession,
}: Admission): Promise<{ token: string; expires_in: number }> {
  if (host.consoleSession && settings.console_sign_in) {
    const granted = await requestConsoleSession();
    if (granted) {
      return { token: granted.token, expires_in: granted.expiresIn };
    }
  }
  if (host.signedIn && settings.host_sign_in) {
    const hostToken = await requestHostToken();
    if (hostToken) {
      const { data } = await startHostSession({
        client: widgetClient,
        body: { app_code: appCode, host_token: hostToken },
        throwOnError: true,
      });
      return data;
    }
  }
  if (host.siteKey && settings.anonymous_enabled) {
    const { data } = await startAnonymousSession({
      client: widgetClient,
      body: {
        app_code: appCode,
        site_key: host.siteKey,
        session_id: anonymousSessionId(),
        origin: host.origin,
      },
      throwOnError: true,
    });
    return data;
  }
  throw new SignInRequiredError();
}

/**
 * The widget session: a short-lived bearer token for the end-user API, renewed
 * before it expires (signed-in visitors get a fresh host/console token each time).
 */
export function useWidgetSession(admission: Partial<Admission> & { appCode: string }) {
  const { appCode, host, settings, requestHostToken, requestConsoleSession } = admission;
  return useQuery({
    queryKey: [
      "widget",
      "session",
      appCode,
      host?.origin,
      host?.signedIn,
      host?.consoleSession,
      host?.siteKey,
    ],
    queryFn: () => {
      if (!host || !settings || !requestHostToken || !requestConsoleSession) {
        throw new Error("not ready");
      }
      return admit({ appCode, host, settings, requestHostToken, requestConsoleSession });
    },
    enabled: Boolean(host && settings && requestHostToken && requestConsoleSession),
    staleTime: Number.POSITIVE_INFINITY,
    refetchInterval: (query) => {
      const expiresIn = query.state.data?.expires_in;
      return expiresIn ? Math.max(expiresIn - RENEW_BEFORE_SECONDS, 30) * 1000 : false;
    },
    retry: false,
  });
}
