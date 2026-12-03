"use client";

import { useTranslation } from "react-i18next";

import { apiErrorCode } from "@/shared/api";

import { ChatPanel } from "./chat-panel";
import { useHostBridge } from "./use-host-bridge";
import { useEmbedSettings, useWidgetSession } from "./use-widget-session";

/**
 * The widget document inside the host page's iframe: connect to the loader,
 * admit the visitor, then chat.
 */
export function ChatWidget({ appCode }: { appCode: string }) {
  const settings = useEmbedSettings(appCode);
  const bridge = useHostBridge(settings.data?.allowed_origins);
  const session = useWidgetSession({
    appCode,
    host: bridge.host ?? undefined,
    settings: settings.data,
    requestHostToken: bridge.requestHostToken,
  });

  if (settings.isError) return <Notice code={apiErrorCode(settings.error) ?? "unknown"} />;
  if (session.isError) return <Notice code={apiErrorCode(session.error) ?? "unknown"} />;
  if (!session.data) return <Connecting />;
  return (
    <ChatPanel
      auth={{
        token: () => session.data?.token,
        renew: async () => (await session.refetch()).data?.token,
      }}
      onClose={bridge.close}
    />
  );
}

function Connecting() {
  const { t } = useTranslation();
  return (
    <main className="flex h-dvh items-center justify-center p-6">
      <p role="status" className="text-sm text-muted">
        {t("widget.connecting")}
      </p>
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
    <main className="flex h-dvh items-center justify-center p-6">
      <p role="alert" className="text-center text-sm">
        {text}
      </p>
    </main>
  );
}
