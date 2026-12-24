"use client";

import { useTranslation } from "react-i18next";

import { CredentialSetting } from "./http-settings";
import { FlagSetting, Group, Hint, Nested, PlainSetting } from "./node-fields";
import type { SettingsProps } from "./node-settings";
import { useWorkflowListener } from "./workflow-queries";

type Stream = { url?: string; credential_id?: string | null };

/** Start on each message of a stream of server-sent events (spec W11-07). */
export function EventStreamSettings({ settings, issueOf, onChange }: SettingsProps) {
  const { t } = useTranslation();
  const stream = settings.sse as Stream | undefined;
  const set = (sse: Stream | undefined) => onChange({ ...settings, sse });
  return (
    <>
      <FlagSetting
        label={t("workflows.start.sse")}
        hint={t("workflows.start.sseHint")}
        value={Boolean(stream)}
        onChange={(on) => set(on ? { url: "" } : undefined)}
      />
      {stream ? (
        <Nested>
          <PlainSetting
            label={t("workflows.start.sseUrl")}
            hint={t("workflows.start.sseUrlHint")}
            value={stream.url ?? ""}
            maxLength={2000}
            onChange={(url) => set({ ...stream, url })}
            issue={issueOf("sse")}
          />
          <CredentialSetting
            value={stream.credential_id ?? null}
            issue={{ setting: "sse", message: null }}
            onChange={(credential_id) => set({ ...stream, credential_id })}
          />
        </Nested>
      ) : null}
    </>
  );
}

/** How the published workflow's connection is now, and why it is not connected. */
export function EventStreamState({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const state = useWorkflowListener(workflowId).data;
  if (!state) return null;
  const reason = state.code
    ? t(`workflows.start.sseReasons.${state.code}` as never, { defaultValue: state.code })
    : null;
  return (
    <Group label={t("workflows.start.sseState")}>
      <p role="status" className="text-sm">
        {t(`workflows.start.sseStates.${state.status}`)}
      </p>
      {reason ? <Hint>{[reason, state.detail].filter(Boolean).join(" ")}</Hint> : null}
      {state.skipped ? (
        <Hint>{t("workflows.start.sseSkipped", { count: state.skipped })}</Hint>
      ) : null}
    </Group>
  );
}
