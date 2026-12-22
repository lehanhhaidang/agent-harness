"use client";

import { Sparkles, X } from "lucide-react";
import Script from "next/script";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useActiveConsoleDeployment } from "@/features/apps";
import { startConsoleSession } from "@/shared/api";
import { cx, IconButton } from "@/shared/ui";

import { useSetupAgentPanel } from "./setup-agent-panel-state";
import { useSetupAgent } from "./setup-agent-queries";
import { SetupWelcome } from "./setup-welcome";

const PANEL_ID = "setup-agent-panel";

/**
 * The Admin UI's assistant (spec P4-03): the Setup Agent's chat once it has a model, and before that a fixed
 * welcome with the key form. Nothing when the admin turned it off.
 *
 * `docked` is for pages that use the whole screen (the workflow editor): the panel takes its own column instead of
 * floating over the page, and the page shows `SetupAgentButton` where it has room for it.
 */
export function SetupAgentLauncher({ docked = false }: { docked?: boolean }) {
  const settings = useSetupAgent();
  const ready = settings.data?.ready ?? false;
  const { open, setOpen } = useSetupAgentPanel(!ready);
  if (!settings.data?.enabled) return null;
  const close = () => setOpen(false);
  return (
    <>
      <PanelFrame open={open} docked={docked}>
        {ready ? <SetupAgentChat open={open} onClose={close} /> : <Welcome onClose={close} />}
      </PanelFrame>
      {docked ? null : <FloatingButton open={open} onToggle={() => setOpen(!open)} />}
    </>
  );
}

/** Opens and closes the panel from a page's own toolbar. */
export function SetupAgentButton() {
  const { t } = useTranslation();
  const settings = useSetupAgent();
  const { open, setOpen } = useSetupAgentPanel(!settings.data?.ready);
  if (!settings.data?.enabled) return null;
  return (
    <IconButton
      variant="secondary"
      label={t("setupAgent.title")}
      side="left"
      aria-expanded={open}
      aria-controls={PANEL_ID}
      onClick={() => setOpen(!open)}
    >
      <Sparkles size={16} aria-hidden="true" className="text-primary" />
    </IconButton>
  );
}

function PanelFrame({
  open,
  docked,
  children,
}: {
  open: boolean;
  docked: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <section
      id={PANEL_ID}
      aria-label={t("setupAgent.title")}
      hidden={!open}
      className={cx(
        "flex-col overflow-hidden border-border bg-surface",
        open && "flex",
        docked
          ? "fixed inset-0 z-40 md:sticky md:top-0 md:z-auto md:h-dvh md:w-[380px] md:shrink-0 md:border-l"
          : "fixed right-4 bottom-20 z-40 h-[min(640px,calc(100dvh-6rem))] w-[min(380px,calc(100vw-2rem))] rounded-panel border shadow-xl",
      )}
    >
      {children}
    </section>
  );
}

function FloatingButton({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  const { t } = useTranslation();
  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={open}
      aria-controls={PANEL_ID}
      aria-label={t("setupAgent.title")}
      className="fixed right-4 bottom-4 z-40 flex size-12 cursor-pointer items-center justify-center rounded-full bg-primary text-primary-foreground shadow-lg hover:brightness-110"
    >
      <Sparkles size={20} aria-hidden="true" />
    </button>
  );
}

function Welcome({ onClose }: { onClose: () => void }) {
  const { t } = useTranslation();
  return (
    <>
      <header className="flex items-center justify-between gap-2 border-b border-border px-4 py-2">
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Sparkles size={16} aria-hidden="true" className="text-primary" />
          {t("setupAgent.title")}
        </h2>
        <IconButton size="sm" label={t("setupAgent.close")} onClick={onClose}>
          <X size={16} aria-hidden="true" />
        </IconButton>
      </header>
      <div className="overflow-y-auto p-4">
        <SetupWelcome />
      </div>
    </>
  );
}

/**
 * The Setup Agent's widget on the console deployment, with the admin's own session. It loads the first time the
 * panel opens and stays mounted after that, so closing the panel keeps the conversation.
 */
function SetupAgentChat({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { data } = useActiveConsoleDeployment();
  const container = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState(false);
  const [opened, setOpened] = useState(open);
  if (open && !opened) setOpened(true);
  const appCode = data?.deployment?.code;
  const deploymentId = data?.deployment?.id;

  useEffect(() => {
    const element = container.current;
    if (!opened || !loaded || !element || !deploymentId || !appCode || !window.HarnessChat) return;
    const widget = window.HarnessChat.init({
      appCode,
      container: element,
      getSession: async () => {
        const res = await startConsoleSession({ throwOnError: true });
        return { token: res.data.token, expiresIn: res.data.expires_in };
      },
    });
    return () => widget.destroy();
  }, [opened, loaded, deploymentId, appCode]);

  // The widget's own header has the close button; it asks the page it is embedded in to close the panel.
  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const frame = container.current?.querySelector("iframe");
      if (event.origin !== window.location.origin || event.source !== frame?.contentWindow) return;
      if ((event.data as { type?: unknown } | null)?.type === "harness:close") onClose();
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [onClose]);

  return (
    <>
      <div ref={container} className="min-h-0 flex-1" />
      <Script src="/embed.js" strategy="afterInteractive" onReady={() => setLoaded(true)} />
    </>
  );
}
