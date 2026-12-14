"use client";

import { type CSSProperties, useEffect } from "react";
import { useTranslation } from "react-i18next";

import { apiErrorCode } from "@/shared/api";
import { useThemePreference } from "@/shared/theme";
import { Skeleton } from "@/shared/ui";

import { adminFixHref } from "./admin-fix";
import { ChatPanel } from "./chat-panel";
import { useHostBridge } from "./use-host-bridge";
import { useEmbedSettings, useWidgetSession } from "./use-widget-session";

/**
 * The widget document inside the host page's iframe: connect to the loader,
 * admit the visitor, then chat.
 */
export function ChatWidget({ appCode }: { appCode: string }) {
  const settings = useEmbedSettings(appCode);
  const bridge = useHostBridge(
    settings.data?.allowed_origins,
    settings.data?.allow_same_origin ?? false,
  );
  const session = useWidgetSession({
    appCode,
    host: bridge.host ?? undefined,
    settings: settings.data,
    requestHostToken: bridge.requestHostToken,
    requestConsoleSession: bridge.requestConsoleSession,
  });

  const appearance = settings.data?.appearance;
  const activeTheme = useWidgetTheme(appearance?.theme, settings.data?.allow_same_origin ?? false);

  if (settings.isError) return <Notice code={apiErrorCode(settings.error) ?? "unknown"} />;
  if (session.isError) return <Notice code={apiErrorCode(session.error) ?? "unknown"} />;
  if (!session.data) return <Connecting />;

  const accentStyle = appearance?.accent_color
    ? ({ "--color-primary": appearance.accent_color } as CSSProperties)
    : undefined;

  return (
    <div data-theme={activeTheme} style={accentStyle} className="h-full">
      <ChatPanel
        auth={{
          token: () => session.data?.token,
          renew: async () => (await session.refetch()).data?.token,
        }}
        scopeKey={appCode}
        historyEnabled={settings.data?.history_enabled ?? true}
        appearance={appearance}
        adminFixHref={settings.data?.console_sign_in ? adminFixHref(session.data.token) : undefined}
        onClose={bridge.close}
      />
    </div>
  );
}

/** True when this iframe is embedded inside the Admin Console on the same origin (e.g. Try it playground). */
function isSameOriginParent(): boolean {
  if (typeof window === "undefined" || window.parent === window) return false;
  try {
    return window.parent.location.origin === window.location.origin;
  } catch {
    return false;
  }
}

/**
 * Resolves the effective widget theme and keeps `html[data-theme]` in sync:
 * - Explicit deployment `appearance.theme` ("light" | "dark") always wins.
 * - For same-origin embeds (Try it playground, Console assistant), follows the Admin Console's
 *   theme setting live via `useThemePreference()` (which listens to `storage` events).
 * - For external embeds with "auto", follows OS `prefers-color-scheme`.
 */
function useWidgetTheme(
  appearanceTheme: string | undefined,
  allowSameOrigin: boolean,
): "light" | "dark" {
  const { resolvedTheme } = useThemePreference();
  let activeTheme: "light" | "dark";
  if (appearanceTheme === "dark" || appearanceTheme === "light") {
    activeTheme = appearanceTheme;
  } else if (allowSameOrigin || isSameOriginParent()) {
    activeTheme = resolvedTheme;
  } else if (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
  ) {
    activeTheme = "dark";
  } else {
    activeTheme = "light";
  }

  useEffect(() => {
    document.documentElement.dataset.theme = activeTheme;
  }, [activeTheme]);

  return activeTheme;
}

function Connecting() {
  const { t } = useTranslation();
  return (
    <main
      role="status"
      aria-label={t("widget.connecting")}
      className="flex h-full flex-col overflow-hidden bg-surface"
    >
      <div className="flex items-center gap-2 border-b border-border px-4 py-3">
        <Skeleton className="h-5 w-28" />
        <Skeleton className="ml-auto h-8 w-20" />
        <Skeleton className="size-8" />
      </div>
      <div className="flex flex-1 flex-col gap-3 p-4">
        <Skeleton className="h-10 w-3/4 rounded-panel" />
        <Skeleton className="h-10 w-1/2 rounded-panel" />
      </div>
      <div className="flex items-center gap-2 border-t border-border p-3">
        <Skeleton className="h-9 flex-1" />
        <Skeleton className="h-9 w-16" />
      </div>
    </main>
  );
}

/** Why the chat cannot open, from a session or settings error code. */
function Notice({ code }: { code: string }) {
  const { t, i18n } = useTranslation();
  const key = `widget.unavailable.${code}`;
  // The code comes from the server, so the key is only known at run time.
  const text = i18n.exists(key)
    ? t(key as "widget.unavailable.unknown")
    : t("widget.unavailable.unknown");
  return (
    <main className="flex h-full items-center justify-center overflow-hidden p-6">
      <p role="alert" className="text-center text-sm">
        {text}
      </p>
    </main>
  );
}
