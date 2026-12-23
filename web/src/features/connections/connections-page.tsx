"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { HttpCredentialsSection } from "@/features/http-credentials";
import { CredentialField, readCredentialValues } from "@/features/providers";
import { type ChannelResponse, type ConnectionResponse, useApiErrorText } from "@/shared/api";
import {
  Badge,
  Button,
  ConfirmButton,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  PageHeader,
  Panel,
  SelectField,
  SkeletonLines,
} from "@/shared/ui";

import {
  useChannels,
  useConnections,
  useCreateConnection,
  useDeleteConnection,
  useRecheckConnection,
  useUpdateConnection,
} from "./connection-queries";

/** The workspace's bots and accounts on messaging platforms, used by workflows and deployments (spec P4-08). */
export function ConnectionsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const channels = useChannels();
  const connections = useConnections();
  const error = channels.error ?? connections.error;

  return (
    <>
      <PageHeader
        title={t("connections.title")}
        description={t("connections.description")}
        actions={channels.data ? <ConnectionDialog channels={channels.data} /> : null}
      />
      <Panel>
        <FormError>{error ? errorText(error) : null}</FormError>
        {!connections.data && !connections.isError ? (
          <SkeletonLines rows={3} label={t("common.loading")} />
        ) : null}
        {connections.data?.length === 0 ? (
          <p className="text-sm text-muted">{t("connections.empty")}</p>
        ) : null}
        {connections.data?.length && channels.data ? (
          <ul className="flex flex-col divide-y divide-border text-sm">
            {connections.data.map((connection) => (
              <ConnectionRow key={connection.id} connection={connection} channels={channels.data} />
            ))}
          </ul>
        ) : null}
      </Panel>
      <HttpCredentialsSection />
    </>
  );
}

function ConnectionRow({
  connection,
  channels,
}: {
  connection: ConnectionResponse;
  channels: ChannelResponse[];
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const recheck = useRecheckConnection();
  const remove = useDeleteConnection();
  const path = { connection_id: connection.id };
  const channel = channels.find((c) => c.name === connection.channel);
  const working = connection.status === "working";
  const account = connection.account.username
    ? `@${connection.account.username}`
    : connection.account.name;
  const usedBy = connection.used_by.map((use) => use.name).join(", ");
  const error = recheck.error ?? remove.error;

  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-medium">{connection.name}</span>
            <Badge tone={working ? "success" : "warning"}>
              {t(`connections.status.${connection.status}`)}
            </Badge>
          </span>
          <span className="text-xs text-muted">
            {channel?.label ?? connection.channel} · {account}
          </span>
          <span className="text-xs text-muted">
            {usedBy ? t("connections.usedBy", { names: usedBy }) : t("connections.unused")}
          </span>
          {!working && connection.last_error ? (
            <span className="text-xs text-warning">{connection.last_error}</span>
          ) : null}
        </span>
        <span className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            disabled={recheck.isPending}
            onClick={() => recheck.mutate({ path })}
          >
            {recheck.isPending ? t("connections.checking") : t("connections.check")}
          </Button>
          {channel ? <ConnectionDialog channels={channels} connection={connection} /> : null}
          <ConfirmButton
            title={t("connections.deleteTitle", { name: connection.name })}
            description={t("connections.deleteHint")}
            confirmLabel={t("common.delete")}
            cancelLabel={t("common.cancel")}
            disabled={connection.used_by.length > 0 || remove.isPending}
            onConfirm={() => remove.mutate({ path })}
          >
            {t("common.delete")}
          </ConfirmButton>
        </span>
      </div>
      <FormError>{error ? errorText(error) : null}</FormError>
    </li>
  );
}

/** Add a connection, or edit `connection`. The platform checks the credentials before anything is saved. */
function ConnectionDialog({
  channels,
  connection,
}: {
  channels: ChannelResponse[];
  connection?: ConnectionResponse;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateConnection();
  const update = useUpdateConnection();
  const mutation = connection ? update : create;
  const [channelName, setChannelName] = useState(connection?.channel ?? channels[0]?.name ?? "");
  const channel = channels.find((c) => c.name === channelName);

  return (
    <FormDialog
      label={connection ? t("common.edit") : t("connections.add")}
      submitLabel={connection ? t("common.save") : t("connections.add")}
      variant={connection ? "secondary" : "primary"}
      title={connection ? t("connections.editTitle") : t("connections.addTitle")}
      description={t("connections.checkHint")}
      cancelLabel={t("common.cancel")}
      error={mutation.isError ? errorText(mutation.error) : null}
      pending={mutation.isPending}
      onOpen={mutation.reset}
      onSubmit={(form, close) => {
        if (!channel) return;
        const name = formText(form, "name").trim();
        const credentials = readCredentialValues(form, channel.credential_schema);
        if (connection) {
          update.mutate(
            { path: { connection_id: connection.id }, body: { name, credentials } },
            { onSuccess: close },
          );
        } else {
          create.mutate(
            { body: { channel: channel.name, name, credentials } },
            { onSuccess: close },
          );
        }
      }}
    >
      {connection ? null : (
        <SelectField
          name="channel"
          label={t("connections.channel")}
          value={channelName}
          onValueChange={setChannelName}
          options={channels.map((c) => ({ value: c.name, label: c.label }))}
        />
      )}
      {channel ? <p className="text-sm text-muted">{channel.description}</p> : null}
      <Field label={t("fields.name")} description={t("connections.nameHint")}>
        <FieldControl name="name" required maxLength={100} defaultValue={connection?.name} />
      </Field>
      {channel?.credential_schema.map((field) => (
        <CredentialField
          key={field.name}
          field={field}
          value={connection?.credentials[field.name]}
        />
      ))}
    </FormDialog>
  );
}
