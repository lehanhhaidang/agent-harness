"use client";

import Link from "next/link";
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
import { Badge, type BadgeTone, FormError, Panel, SelectField, TextareaField } from "@/shared/ui";
import { ROUTES } from "@/shared/routes";

import { ChannelAccessPanel } from "./channel-access";
import { useUpdateDeployment } from "./deployment-queries";

const STATE_TONE: Record<ChannelConnectionState, BadgeTone> = {
  connected: "success",
  disconnected: "neutral",
  error: "danger",
};

function connectionAccountLabel(connection: ConnectionResponse | undefined): string | null {
  if (!connection) return null;
  return connection.account.username ? `@${connection.account.username}` : connection.account.name;
}

/** Channel-specific connection, receive mode, scope, and access settings (spec P4-08, P4-12). */
export function ChannelSettings({ deployment }: { deployment: DeploymentResponse }) {
  const channels = useChannels();
  const connections = useConnections();
  if (deployment.kind !== "channel" || !deployment.channel_settings) return null;

  const channelMeta = channels.data?.find((c) => c.name === deployment.channel);
  const connection = connections.data?.find((c) => c.id === deployment.connection_id);
  return (
    <>
      <ChannelConnectionPanel
        deployment={deployment}
        settings={deployment.channel_settings}
        channelMeta={channelMeta}
        connection={connection}
      />
      <ChannelAccessPanel deployment={deployment} settings={deployment.channel_settings} />
    </>
  );
}

function ChannelConnectionPanel({
  deployment,
  settings,
  channelMeta,
  connection,
}: {
  deployment: DeploymentResponse;
  settings: ChannelDeploymentSettingsResponse;
  channelMeta: ChannelResponse | undefined;
  connection: ConnectionResponse | undefined;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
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
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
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
  onPatch: (body: { discord_scope: DiscordReplyScope }) => void;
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
      <p className="text-xs text-muted">{t("deployments.channel.discordGatewayHint")}</p>
    </>
  );
}
