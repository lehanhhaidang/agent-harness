"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useConnections } from "@/features/connections";
import { AllowedUsersEditor } from "@/features/deployments";
import {
  addWorkflowChatMutation,
  connectWorkflowBotMutation,
  type DeploymentResponse,
  listWorkflowBotsOptions,
  listWorkflowBotsQueryKey,
  removeWorkflowBotMutation,
  updateWorkflowBotMutation,
  useApiErrorText,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  Button,
  CheckboxField,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  SelectField,
} from "@/shared/ui";

import { ChoiceSetting, Group, Nested, NumberSetting, PlainSetting } from "./node-fields";
import type { SettingsProps } from "./node-settings";

/** Chat apps whose bots can start a workflow; the API has the same list. */
const CHANNELS = ["telegram", "discord"];
const SITES = ["widget", "api"] as const;
type AccessMode = "anyone" | "allowlist";

/** How a chat message starts the workflow, under Start's chat setting (spec W10-10). */
export function ChatTriggerSettings({ settings, issueOf, onChange }: SettingsProps) {
  const { t } = useTranslation();
  const chat = settings.chat as Record<string, unknown>;
  const set = (name: string, value: unknown) =>
    onChange({ ...settings, chat: { ...chat, [name]: value } });
  const busy = chat.on_busy ?? "queue";
  return (
    <Nested>
      <ChoiceSetting
        label={t("workflows.chat.onBusy")}
        hint={t("workflows.chat.onBusyHint")}
        value={busy}
        options={(["queue", "skip", "parallel"] as const).map((value) => ({
          value,
          label: t(`workflows.chat.busy.${value}`),
        }))}
        onChange={(value) => set("on_busy", value)}
        issue={issueOf("chat")}
      />
      {busy === "queue" ? (
        <NumberSetting
          label={t("workflows.chat.queueLimit")}
          min={1}
          max={100}
          step={1}
          value={chat.queue_limit ?? 5}
          onChange={(value) => set("queue_limit", value)}
        />
      ) : null}
      <NumberSetting
        label={t("workflows.chat.history")}
        hint={t("workflows.chat.historyHint", { example: "{{start.message.history}}" })}
        min={0}
        max={50}
        step={1}
        value={chat.history ?? 0}
        onChange={(value) => set("history", value)}
      />
      <PlainSetting
        label={t("workflows.chat.failedText")}
        hint={t("workflows.chat.failedTextHint")}
        value={chat.failed_text ?? ""}
        maxLength={2000}
        onChange={(value) => set("failed_text", value || undefined)}
      />
    </Nested>
  );
}

/** The bots people write to, connected and changed at once: they are not part of the draft. */
export function WorkflowBots({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const bots = useQuery(listWorkflowBotsOptions({ path: { workflow_id: workflowId } }));
  return (
    <Group label={t("workflows.chat.bots")} hint={t("workflows.chat.botsHint")}>
      {bots.isError ? <FormError>{errorText(bots.error)}</FormError> : null}
      {(bots.data ?? []).map((bot) => (
        <BotCard key={bot.id} bot={bot} workflowId={workflowId} />
      ))}
      <div className="flex flex-wrap gap-2">
        <ConnectBot workflowId={workflowId} />
        <AddSite workflowId={workflowId} />
      </div>
    </Group>
  );
}

function useRefreshBots(workflowId: string) {
  const client = useQueryClient();
  const queryKey = listWorkflowBotsQueryKey({ path: { workflow_id: workflowId } });
  return () => client.invalidateQueries({ queryKey });
}

function BotCard({ bot, workflowId }: { bot: DeploymentResponse; workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const refresh = useRefreshBots(workflowId);
  const update = useMutation({ ...updateWorkflowBotMutation(), onSuccess: refresh });
  const remove = useMutation({ ...removeWorkflowBotMutation(), onSuccess: refresh });
  const path = { workflow_id: workflowId, bot_id: bot.id };
  const settings = bot.channel_settings;
  const pending = update.isPending || remove.isPending;
  const failure = update.error ?? remove.error;
  const page = ROUTES.workflowChat(workflowId, bot.id);
  if (!settings) {
    const state = bot.enabled ? t("workflows.on") : t("workflows.off");
    return (
      <Link
        href={page}
        className="flex flex-col gap-1 rounded-control border border-border p-3 text-sm hover:bg-foreground/4"
      >
        <span className="font-medium">{bot.name}</span>
        <span className="text-xs text-muted">
          {t(`deployments.kinds.${bot.kind}`)} · {state}
        </span>
      </Link>
    );
  }
  return (
    <div className="flex flex-col gap-3 rounded-control border border-border p-3">
      <div className="flex items-center justify-between gap-2">
        <CheckboxField
          label={bot.name}
          checked={bot.enabled}
          disabled={pending}
          onCheckedChange={(enabled) => update.mutate({ path, body: { enabled } })}
        />
        <Button variant="ghost" disabled={pending} onClick={() => remove.mutate({ path })}>
          {t("deployments.channel.removeBot")}
        </Button>
      </div>
      <p className="text-xs text-muted">
        {t(`deployments.channel.states.${settings.connection_state}`)}
        {settings.connection_error ? ` · ${settings.connection_error}` : ""}
      </p>
      <AccessField
        value={settings.access_mode}
        onChange={(access_mode) => update.mutate({ path, body: { access_mode } })}
      />
      {settings.access_mode === "allowlist" ? (
        <AllowedUsersEditor
          connectionId={bot.connection_id ?? ""}
          channel={bot.channel ?? ""}
          users={settings.allowed_users}
          pending={pending}
          onChange={(allowed_users) => update.mutate({ path, body: { allowed_users } })}
        />
      ) : null}
      <Link href={page} className="text-xs text-primary hover:underline">
        {t("workflows.chat.moreSettings")}
      </Link>
      <FormError>{failure ? errorText(failure) : null}</FormError>
    </div>
  );
}

function AccessField({
  value,
  onChange,
}: {
  value: AccessMode | null;
  onChange: (value: AccessMode) => void;
}) {
  const { t } = useTranslation();
  return (
    <SelectField
      label={t("deployments.channel.whoCanChat")}
      value={value}
      placeholder={t("workflows.choose")}
      onValueChange={(next) => onChange(next as AccessMode)}
      options={(["anyone", "allowlist"] as const).map((mode) => ({
        value: mode,
        label: t(`deployments.channel.accessModes.${mode}`),
      }))}
    />
  );
}

/** A widget or API starts switched off: its page has the origins, keys, and limits it needs first. */
function AddSite({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const refresh = useRefreshBots(workflowId);
  const add = useMutation({ ...addWorkflowChatMutation(), onSuccess: refresh });
  const [kind, setKind] = useState<(typeof SITES)[number]>("widget");
  return (
    <FormDialog
      label={t("workflows.chat.addSite")}
      variant="secondary"
      title={t("workflows.chat.addSite")}
      description={t("workflows.chat.addSiteHint")}
      submitLabel={t("deployments.channel.addOne")}
      cancelLabel={t("common.cancel")}
      pending={add.isPending}
      error={add.isError ? errorText(add.error) : null}
      onOpen={() => add.reset()}
      onSubmit={(form, close) =>
        add.mutate(
          {
            path: { workflow_id: workflowId },
            body: { kind, name: formText(form, "name").trim() },
          },
          { onSuccess: close },
        )
      }
    >
      <SelectField
        label={t("deployments.kind")}
        value={kind}
        onValueChange={(next) => setKind(next as typeof kind)}
        options={SITES.map((value) => ({ value, label: t(`deployments.kinds.${value}`) }))}
      />
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={128} />
      </Field>
    </FormDialog>
  );
}

function ConnectBot({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const refresh = useRefreshBots(workflowId);
  const connections = useConnections();
  const connect = useMutation({ ...connectWorkflowBotMutation(), onSuccess: refresh });
  const [connection, setConnection] = useState<string | null>(null);
  // Nobody is let in by default: a message starts real work.
  const [access, setAccess] = useState<AccessMode | null>(null);
  const offered = (connections.data ?? []).filter((c) => CHANNELS.includes(c.channel));
  return (
    <FormDialog
      label={t("workflows.chat.connect")}
      variant="secondary"
      title={t("workflows.chat.connect")}
      description={t("workflows.chat.connectHint")}
      submitLabel={t("workflows.chat.connectNow")}
      cancelLabel={t("common.cancel")}
      pending={connect.isPending || !connection || !access}
      error={connect.isError ? errorText(connect.error) : null}
      onOpen={() => {
        setConnection(null);
        setAccess(null);
        connect.reset();
      }}
      onSubmit={(_, close) => {
        if (!connection || !access) return;
        connect.mutate(
          {
            path: { workflow_id: workflowId },
            body: { connection_id: connection, access_mode: access },
          },
          { onSuccess: close },
        );
      }}
    >
      <SelectField
        label={t("workflows.chat.bot")}
        value={connection}
        placeholder={t("workflows.choose")}
        onValueChange={setConnection}
        options={offered.map((c) => ({
          value: c.id,
          label: c.account.username ? `${c.name} (@${c.account.username})` : c.name,
        }))}
      />
      {connections.data && !offered.length ? (
        <p className="text-xs text-muted">
          {t("workflows.send.noConnections")}{" "}
          <Link href={ROUTES.connections} className="text-primary hover:underline">
            {t("nav.connections")}
          </Link>
        </p>
      ) : null}
      <AccessField value={access} onChange={setAccess} />
    </FormDialog>
  );
}
