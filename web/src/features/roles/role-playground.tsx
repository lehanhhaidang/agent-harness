"use client";

import Script from "next/script";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { type RoleResponse, startPlaygroundSession, useApiErrorText } from "@/shared/api";
import { Button, FormError, Panel, SelectField } from "@/shared/ui";

/**
 * Chats with a role's saved draft prompt, using the app's real knowledge and tools (spec UI-02).
 * The chat runs in the same widget as everywhere else, on the app's hidden playground deployment.
 */
export function RolePlayground({ roles, roleId }: { roles: RoleResponse[]; roleId: string }) {
  const { t } = useTranslation();
  const [chosen, setChosen] = useState(roleId);
  // A new chat remounts the widget; history is off there, so it starts empty.
  const [chat, setChat] = useState(0);
  const role = roles.some((r) => r.id === chosen) ? chosen : roleId;

  return (
    <Panel title={t("roles.playground.title")} description={t("roles.playground.description")}>
      <div className="flex flex-wrap items-end gap-3">
        {roles.length > 1 ? (
          <SelectField
            className="min-w-40 flex-1"
            label={t("roles.playground.role")}
            options={roles.map((r) => ({ value: r.id, label: r.name }))}
            value={role}
            onValueChange={setChosen}
          />
        ) : null}
        <Button variant="secondary" onClick={() => setChat((current) => current + 1)}>
          {t("roles.playground.clear")}
        </Button>
      </div>
      <PlaygroundChat key={`${role}:${chat}`} roleId={role} />
    </Panel>
  );
}

function PlaygroundChat({ roleId }: { roleId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const container = useRef<HTMLDivElement>(null);
  const [loaded, setLoaded] = useState(false);
  const [failure, setFailure] = useState<unknown>(null);
  const title = t("roles.playground.title");

  useEffect(() => {
    const element = container.current;
    if (!loaded || !element || !window.HarnessChat) return;
    const chat = window.HarnessChat;
    let widget: { destroy: () => void } | null = null;
    let cancelled = false;
    const session = () => startPlaygroundSession({ path: { role_id: roleId }, throwOnError: true });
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
  }, [loaded, roleId, title]);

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
