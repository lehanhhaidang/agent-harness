"use client";

import { useQuery } from "@tanstack/react-query";

import {
  getStandaloneSettings,
  type StandaloneSettingsResponse,
  startPrivateStandaloneSession,
  startPublicStandaloneSession,
  tokenRenewalDelayMs,
  widgetClient,
} from "@/shared/api";
import { STANDALONE_SESSION_PREFIX } from "@/shared/storage";

function standaloneSessionId(code: string): string {
  const key = `${STANDALONE_SESSION_PREFIX}${code}`;
  try {
    const existing = localStorage.getItem(key);
    if (existing) return existing;
    const created = crypto.randomUUID();
    localStorage.setItem(key, created);
    return created;
  } catch {
    return crypto.randomUUID();
  }
}

export type StandaloneSession = {
  token: string;
  expiresIn: number;
  email: string | null;
};

export function useStandaloneSettings(code: string) {
  return useQuery({
    queryKey: ["standalone", "settings", code],
    queryFn: async () =>
      (
        await getStandaloneSettings({
          client: widgetClient,
          path: { code },
          throwOnError: true,
        })
      ).data,
    retry: false,
  });
}

export function useStandaloneSession(
  code: string,
  settings: StandaloneSettingsResponse | undefined,
) {
  return useQuery({
    queryKey: ["standalone", "session", code, settings?.access_mode],
    queryFn: async (): Promise<StandaloneSession> => {
      if (!settings) throw new Error("not ready");
      if (settings.access_mode === "public") {
        const { data } = await startPublicStandaloneSession({
          client: widgetClient,
          path: { code },
          body: { session_id: standaloneSessionId(code) },
          throwOnError: true,
        });
        return { token: data.token, expiresIn: data.expires_in, email: null };
      }
      const { data } = await startPrivateStandaloneSession({
        path: { code },
        throwOnError: true,
      });
      return {
        token: data.token,
        expiresIn: data.expires_in,
        email: data.caller.attributes.email ?? null,
      };
    },
    enabled: Boolean(settings),
    staleTime: Number.POSITIVE_INFINITY,
    refetchInterval: (query) => tokenRenewalDelayMs(query.state.data?.expiresIn),
    retry: false,
  });
}
