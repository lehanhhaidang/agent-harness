"use client";

import { useTranslation } from "react-i18next";

import {
  ChoiceSetting,
  FlagSetting,
  JsonSetting,
  Nested,
  NumberSetting,
  TextSetting,
} from "./node-fields";
import type { SettingsProps } from "./node-settings";
import { PairsSetting } from "./pairs-setting";

/** Whether a webhook call waits for the workflow's own answer, under Start's webhook setting. */
export function WebhookWait({ settings: s, issueOf, onChange }: SettingsProps) {
  const { t } = useTranslation();
  const waits = s.response === "wait";
  return (
    <Nested>
      <FlagSetting
        label={t("workflows.reply.wait")}
        hint={t("workflows.reply.waitHint")}
        value={waits}
        onChange={(on) =>
          onChange({ ...s, response: on ? "wait" : undefined, response_seconds: undefined })
        }
      />
      {waits ? (
        <NumberSetting
          label={t("workflows.reply.seconds")}
          hint={t("workflows.reply.secondsHint")}
          issue={issueOf("response_seconds")}
          min={1}
          max={120}
          step={1}
          value={s.response_seconds ?? 30}
          onChange={(response_seconds) => onChange({ ...s, response_seconds })}
        />
      ) : null}
    </Nested>
  );
}

/** What the caller of a waiting webhook gets. */
export function ReplySettings({ node, settings: s, variables, issueOf, onChange }: SettingsProps) {
  const { t } = useTranslation();
  const field = (key: string) => ({
    value: s[key],
    issue: issueOf(key),
    onChange: (value: unknown) => onChange({ ...s, [key]: value }),
  });
  const kind = s.respond_with ?? "json";
  return (
    <>
      <ChoiceSetting
        {...field("respond_with")}
        label={t("workflows.reply.respondWith")}
        value={kind}
        options={(["json", "text", "empty"] as const).map((value) => ({
          value,
          label: t(`workflows.reply.kinds.${value}`),
        }))}
        // Each kind has its own body: an object is not text.
        onChange={(respond_with) =>
          onChange({ ...s, respond_with, body: respond_with === "json" ? {} : "" })
        }
      />
      {kind === "json" ? (
        <JsonSetting
          key={`${node.key}:body`}
          {...field("body")}
          value={s.body ?? {}}
          label={t("workflows.http.body")}
          hint={t("workflows.http.typedBodyHint")}
        />
      ) : null}
      {kind === "text" ? (
        <TextSetting
          {...field("body")}
          inputKey={`${node.key}:text`}
          label={t("workflows.reply.text")}
          variables={variables}
        />
      ) : null}
      <NumberSetting
        {...field("status")}
        label={t("workflows.reply.status")}
        min={200}
        max={599}
        step={1}
        value={s.status ?? 200}
      />
      <PairsSetting
        {...field("headers")}
        key={`${node.key}:headers`}
        inputKey={`${node.key}:headers`}
        label={t("workflows.http.headers")}
        hint={t("workflows.reply.headersHint")}
        nameLabel={t("workflows.http.name")}
        valueLabel={t("workflows.http.value")}
        variables={variables}
      />
    </>
  );
}
