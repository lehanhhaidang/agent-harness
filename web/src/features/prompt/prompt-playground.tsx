"use client";

import Script from "next/script";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { startPlaygroundSession, useApiErrorText } from "@/shared/api";
import { Button, FormError, Panel } from "@/shared/ui";

/**
 * Chats with the agent's saved draft prompt, using its real knowledge and tools (spec UI-02).
 * The chat runs in the same widget as everywhere else, on the agent's hidden playground deployment.
 */
export function PromptPlayground({ appId }: { appId: string }) {
  const { t } = useTranslation();
  // A new chat remounts the widget; history is off there, so it starts empty.
  const [chat, setChat] = useState(0);

  return (
    <Panel title={t("prompt.playground.title")} description={t("prompt.playground.description")}>
      <div className="flex justify-end">
        <Button variant="secondary" onClick={() => setChat((current) => current + 1)}>
          {t("prompt.playground.clear")}
        </Button>
      </div>
      <PlaygroundChat key={chat} appId={appId} />
    </Panel>
  );
}

function PlaygroundChat({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const container = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);
  const title = t("prompt.playground.title");

  useEffect(() => {
    const element = container.current;
    if (!loaded || !element || !window.HarnessChat) return;
    const chat = window.HarnessChat;
    let widget: { destroy: () => void } | null = null;
    let cancelled = false;
    const session = () => startPlaygroundSession({ path: { app_id: appId }, throwOnError: true });
    session().then(
      (first) => {
        if (cancelled) return;
        let pending: typeof first | null = first;
        widget = chat.init({
          appCode: first.data.app_code,
          container: element,
          title,
          getSession: async () => {
            const res = pending ?? (await session());
            pending = null;
            return { token: res.data.token, expiresIn: res.data.expires_in };
          },
        });
      },
      (error: unknown) => {
        if (!cancelled) setFailure(error);
      },
    );
    return () => {
      cancelled = true;
      widget?.destroy();
    };
  }, [loaded, appId, title]);

  return (
    <>
      <Script src="/embed.js" strategy="afterInteractive" onReady={() => setLoaded(true)} />
      {failure ? <FormError>{errorText(failure)}</FormError> : null}
      <div
        ref={container}
        className="h-[32rem] overflow-hidden rounded-control border border-border bg-background"
      />
    </>
  );
}
