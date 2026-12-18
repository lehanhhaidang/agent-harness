"use client";

import { useQuery } from "@tanstack/react-query";

import {
  type EmbedSettingsResponse,
  ERROR_CODES,
  getEmbedSettings,
  startAnonymousSession,
  startHostSession,
  tokenRenewalDelayMs,
  widgetClient,
} from "@/shared/api";
import { WIDGET_SESSION_ID_KEY } from "@/shared/storage";

import type { ConsoleSessionGrant } from "./host-messages";
import type { HostLink } from "./use-host-bridge";

/** Neither sign-in path is open to this visitor. Carries a code like API errors do. */
class SignInRequiredError extends Error {
  readonly code = ERROR_CODES.signInRequired;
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
    const stored = localStorage.getItem(WIDGET_SESSION_ID_KEY);
    if (stored) return stored;
    const created = crypto.randomUUID();
    localStorage.setItem(WIDGET_SESSION_ID_KEY, created);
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
    refetchInterval: (query) => tokenRenewalDelayMs(query.state.data?.expires_in),
    retry: false,
  });
}
