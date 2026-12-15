"use client";

import { Sparkles, X } from "lucide-react";
import Script from "next/script";
import { useEffect, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { useActiveConsoleDeployment } from "@/features/apps";
import { startConsoleSession } from "@/shared/api";
import { cx } from "@/shared/ui";

import { useSetupAgent } from "./setup-agent-queries";
import { SetupWelcome } from "./setup-welcome";

/**
 * The Admin UI's assistant (spec P4-03): the Setup Agent's chat once it has a model, and before that a fixed
 * welcome with the key form. Nothing when the admin turned it off.
 */
export function SetupAgentLauncher() {
  const settings = useSetupAgent();
  if (!settings.data?.enabled) return null;
  return settings.data.ready ? <SetupAgentChat /> : <WelcomeLauncher />;
}

/** The Setup Agent's widget, mounted on the console deployment with the admin's own session. */
function SetupAgentChat() {
  const { data } = useActiveConsoleDeployment();
  const [loaded, setLoaded] = useState(false);
  const active = data?.deployment ?? null;
  const deploymentId = active?.id;
  const appCode = active?.code;

  useEffect(() => {
    if (!loaded || !deploymentId || !appCode || !window.HarnessChat) return;
    const widget = window.HarnessChat.init({
      appCode,
      getSession: async () => {
        const res = await startConsoleSession({ throwOnError: true });
        return { token: res.data.token, expiresIn: res.data.expires_in };
      },
    });
    return () => widget.destroy();
  }, [loaded, deploymentId, appCode]);

  return <Script src="/embed.js" strategy="afterInteractive" onReady={() => setLoaded(true)} />;
}

/** A floating button like the widget's, opening the welcome: no model can answer yet, so no chat runs. */
function WelcomeLauncher() {
  const { t } = useTranslation();
  const panelId = useId();
  const [open, setOpen] = useState(true);
  return (
    <div className="fixed right-4 bottom-4 z-40 flex flex-col items-end gap-3">
      {open ? (
        <section
          id={panelId}
          aria-label={t("setupAgent.title")}
          className={cx(
            "flex max-h-[min(640px,calc(100dvh-6rem))] w-[min(380px,calc(100vw-2rem))] flex-col overflow-hidden",
            "rounded-panel border border-border bg-surface shadow-xl",
          )}
        >
          <header className="flex items-center justify-between gap-2 border-b border-border px-4 py-3">
            <h2 className="flex items-center gap-2 text-sm font-semibold">
              <Sparkles size={16} aria-hidden="true" className="text-primary" />
              {t("setupAgent.title")}
            </h2>
            <button
              type="button"
              onClick={() => setOpen(false)}
              aria-label={t("setupAgent.close")}
              className="rounded-control p-1 text-muted hover:bg-foreground/5 hover:text-foreground"
            >
              <X size={16} aria-hidden="true" />
            </button>
          </header>
          <div className="overflow-y-auto px-4 py-4">
            <SetupWelcome />
          </div>
        </section>
      ) : null}
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        aria-controls={panelId}
        aria-label={t("setupAgent.title")}
        className="flex size-12 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-lg hover:brightness-110"
      >
        <Sparkles size={20} aria-hidden="true" />
      </button>
    </div>
  );
}
