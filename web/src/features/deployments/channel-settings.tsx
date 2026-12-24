"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useChannels, useConnections } from "@/features/connections";
import {
  type ChannelConnectionState,
  type ChannelDeploymentSettingsResponse,
  type ChannelReceiveMode,
  type ChannelResponse,
  type ConnectionResponse,
  type DeploymentResponse,
  type DiscordReplyScope,
  useApiErrorText,
} from "@/shared/api";
import {
  Badge,
  type BadgeTone,
  CheckboxField,
  FormDialog,
  FormError,
  Panel,
  SelectField,
  TextareaField,
  TypeToConfirmButton,
} from "@/shared/ui";
import { ROUTES } from "@/shared/routes";

import { ChannelAccessPanel } from "./channel-access";
import { useDeleteDeployment, useUpdateDeployment } from "./deployment-queries";

const STATE_TONE: Record<ChannelConnectionState, BadgeTone> = {
  connected: "success",
  disconnected: "neutral",
  error: "danger",
};

function connectionAccountLabel(connection: ConnectionResponse | undefined): string | null {
  if (!connection) return null;
  return connection.account.username ? `@${connection.account.username}` : connection.account.name;
}

/** Channel-specific connection, receive mode, scope, and access settings (spec P4-08, P4-12, P4-13). */
export function ChannelSettings({
  deployment,
  backTo,
}: {
  deployment: DeploymentResponse;
  backTo: string;
}) {
  const channels = useChannels();
  const connections = useConnections();
  if (deployment.kind !== "channel" || !deployment.channel_settings) return null;

  const channelMeta = channels.data?.find((c) => c.name === deployment.channel);
  const sameChannelConnections = (connections.data ?? []).filter(
    (c) => c.channel === deployment.channel,
  );
  const connection = sameChannelConnections.find((c) => c.id === deployment.connection_id);
  return (
    <>
      <ChannelConnectionPanel
        deployment={deployment}
        backTo={backTo}
        settings={deployment.channel_settings}
        channelMeta={channelMeta}
        connection={connection}
        sameChannelConnections={sameChannelConnections}
      />
      <ChannelAccessPanel deployment={deployment} settings={deployment.channel_settings} />
    </>
  );
}

function ChannelConnectionPanel({
  deployment,
  backTo,
  settings,
  channelMeta,
  connection,
  sameChannelConnections,
}: {
  deployment: DeploymentResponse;
  backTo: string;
  settings: ChannelDeploymentSettingsResponse;
  channelMeta: ChannelResponse | undefined;
  connection: ConnectionResponse | undefined;
  sameChannelConnections: readonly ConnectionResponse[];
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const remove = useDeleteDeployment();
  const onPatch = (body: Parameters<typeof update.mutate>[0]["body"]) =>
    update.mutate({ path: { deployment_id: deployment.id }, body });

  return (
    <Panel
      layout="split"
      title={t("deployments.channel.connectionTitle")}
      description={t("deployments.channel.connectionHint")}
    >
      <ConnectionSummaryBar
        name={connection?.name ?? channelMeta?.label ?? deployment.channel ?? ""}
        account={connectionAccountLabel(connection)}
        state={settings.connection_state}
      />
      <div className="flex flex-wrap items-center gap-2">
        <ChangeBotDialog deployment={deployment} connections={sameChannelConnections} />
        <TypeToConfirmButton
          label={t("deployments.channel.removeBot")}
          title={t("deployments.deleteConfirm", { name: deployment.name })}
          description={t("deployments.deleteHint")}
          expectedText={deployment.name}
          promptLabel={t("common.confirmType", { name: deployment.name })}
          confirmLabel={t("deployments.channel.removeBot")}
          cancelLabel={t("common.cancel")}
          disabled={remove.isPending}
          onConfirm={() =>
            remove.mutate(
              { path: { deployment_id: deployment.id } },
              { onSuccess: () => router.replace(backTo) },
            )
          }
        />
      </div>
      {settings.connection_error ? (
        <p className="text-xs text-danger">{settings.connection_error}</p>
      ) : null}
      {deployment.channel === "telegram" ? (
        <TelegramChannelFields
          deploymentId={deployment.id}
          settings={settings}
          publicHttpsAvailable={channelMeta?.public_https_available ?? true}
          onPatch={onPatch}
        />
      ) : null}
      {deployment.channel === "discord" ? (
        <DiscordChannelFields settings={settings} onPatch={onPatch} />
      ) : null}
      <div className="flex flex-col gap-1">
        <CheckboxField
          name="show_sources"
          label={t("deployments.channel.showSources")}
          checked={settings.show_sources}
          onCheckedChange={(show_sources) => onPatch({ show_sources })}
        />
        <p className="pl-6 text-xs text-muted">{t("deployments.channel.showSourcesHint")}</p>
      </div>
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
    </Panel>
  );
}

function ChangeBotDialog({
  deployment,
  connections,
}: {
  deployment: DeploymentResponse;
  connections: readonly ConnectionResponse[];
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const [connectionId, setConnectionId] = useState<string | null>(null);

  const options = connections.map((item) => {
    const isCurrent = item.id === deployment.connection_id;
    const otherUse = !isCurrent ? item.used_by.find((use) => use.kind === "deployment") : undefined;
    const suffix = isCurrent
      ? t("deployments.channel.currentBot")
      : otherUse
        ? t("deployments.channel.usedByDeployment", { name: otherUse.name })
        : null;
    return {
      value: item.id,
      label: suffix ? `${item.name} (${suffix})` : item.name,
      disabled: isCurrent || Boolean(otherUse),
    };
  });
  const hasAvailable = options.some((option) => !option.disabled);

  return (
    <FormDialog
      label={t("deployments.channel.changeBot")}
      title={t("deployments.channel.changeBotTitle")}
      description={t("deployments.channel.changeBotHint")}
      submitLabel={t("deployments.channel.changeBotConfirm")}
      cancelLabel={t("common.cancel")}
      error={update.isError ? errorText(update.error) : null}
      pending={update.isPending || !connectionId || connectionId === deployment.connection_id}
      onOpen={() => {
        update.reset();
        setConnectionId(null);
      }}
      onSubmit={(_form, close) => {
        if (!connectionId || connectionId === deployment.connection_id) return;
        update.mutate(
          { path: { deployment_id: deployment.id }, body: { connection_id: connectionId } },
          { onSuccess: close },
        );
      }}
    >
      {hasAvailable ? (
        <SelectField
          name="connection_id"
          label={t("deployments.channel.connectionLabel")}
          placeholder={t("deployments.channel.chooseConnection")}
          value={connectionId}
          onValueChange={setConnectionId}
          required
          options={options}
        />
      ) : (
        <p className="text-sm text-muted">
          {t("deployments.channel.noOtherConnections")}{" "}
          <Link href={ROUTES.connections} className="font-medium text-primary hover:underline">
            {t("connections.title")}
          </Link>
          .
        </p>
      )}
    </FormDialog>
  );
}

function ConnectionSummaryBar({
  name,
  account,
  state,
}: {
  name: string;
  account: string | null;
  state: ChannelConnectionState;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-border bg-background/40 px-3 py-2.5 text-sm">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <span className="truncate font-medium">{name}</span>
        {account ? <span className="truncate text-xs text-muted">{account}</span> : null}
        <Badge tone={STATE_TONE[state]}>{t(`deployments.channel.states.${state}`)}</Badge>
      </div>
      <Link href={ROUTES.connections} className="text-xs font-medium text-primary hover:underline">
        {t("deployments.channel.manageConnections")}
      </Link>
    </div>
  );
}

function TelegramChannelFields({
  deploymentId,
  settings,
  publicHttpsAvailable,
  onPatch,
}: {
  deploymentId: string;
  settings: ChannelDeploymentSettingsResponse;
  publicHttpsAvailable: boolean;
  onPatch: (body: { receive_mode?: ChannelReceiveMode; welcome_message?: string }) => void;
}) {
  const { t } = useTranslation();
  const webhookDisabled = !publicHttpsAvailable && settings.receive_mode !== "webhook";
  const modeHint = publicHttpsAvailable
    ? t("deployments.channel.receiveModeHint")
    : t("deployments.channel.webhookNeedsHttps");
  const options = [
    {
      value: "webhook",
      label: t("deployments.channel.receiveModes.webhook"),
      disabled: webhookDisabled,
    },
    { value: "polling", label: t("deployments.channel.receiveModes.polling") },
  ];
  return (
    <>
      <SelectField
        name="receive_mode"
        className="max-w-sm"
        label={t("deployments.channel.receiveMode")}
        description={modeHint}
        value={settings.receive_mode}
        onValueChange={(next) =>
          onPatch({ receive_mode: next === "webhook" ? "webhook" : "polling" })
        }
        options={options}
      />
      <TextareaField
        key={`${deploymentId}-welcome-${settings.welcome_message ?? ""}`}
        name="welcome_message"
        className="max-w-md"
        label={t("deployments.channel.welcomeMessage")}
        description={t("deployments.channel.welcomeMessageHint")}
        defaultValue={settings.welcome_message ?? ""}
        placeholder={t("deployments.channel.welcomePlaceholder")}
        onBlur={(event) => {
          const next = event.currentTarget.value.trim();
          if (next !== (settings.welcome_message ?? "")) onPatch({ welcome_message: next });
        }}
      />
    </>
  );
}

function DiscordChannelFields({
  settings,
  onPatch,
}: {
  settings: ChannelDeploymentSettingsResponse;
  onPatch: (body: { discord_scope?: DiscordReplyScope; mention_everyone?: boolean }) => void;
}) {
  const { t } = useTranslation();
  return (
    <>
      <SelectField
        name="discord_scope"
        className="max-w-sm"
        label={t("deployments.channel.discordScope")}
        description={t("deployments.channel.discordScopeHint")}
        value={settings.discord_scope}
        onValueChange={(next) =>
          onPatch({ discord_scope: next === "dm_only" ? "dm_only" : "dm_and_mentions" })
        }
        options={[
          {
            value: "dm_and_mentions",
            label: t("deployments.channel.discordScopes.dm_and_mentions"),
          },
          { value: "dm_only", label: t("deployments.channel.discordScopes.dm_only") },
        ]}
      />
      <div className="flex flex-col gap-1">
        <CheckboxField
          name="mention_everyone"
          label={t("deployments.channel.mentionEveryone")}
          checked={settings.mention_everyone}
          onCheckedChange={(mention_everyone) => onPatch({ mention_everyone })}
        />
        <p className="pl-6 text-xs text-muted">{t("deployments.channel.mentionEveryoneHint")}</p>
      </div>
      <p className="text-xs text-muted">{t("deployments.channel.discordGatewayHint")}</p>
    </>
  );
}
