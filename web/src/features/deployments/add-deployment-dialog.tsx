"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useChannels, useConnections } from "@/features/connections";
import { type ChannelResponse, type ConnectionResponse, useApiErrorText } from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import { Field, FieldControl, FormDialog, formText, SelectField } from "@/shared/ui";

import { useCreateDeployment } from "./deployment-queries";

const CREATABLE = ["widget", "standalone", "api"] as const;
type Creatable = (typeof CREATABLE)[number];

type TranslateFn = (key: string, options?: Record<string, unknown>) => string;

function buildKindOptions(t: TranslateFn, channels: readonly ChannelResponse[]) {
  return [
    ...CREATABLE.map((kind) => ({ value: kind, label: t(`deployments.kinds.${kind}`) })),
    ...channels.map((channel) => ({ value: `channel:${channel.name}`, label: channel.label })),
  ];
}

function buildConnectionOptions(
  t: TranslateFn,
  connections: readonly ConnectionResponse[],
  channelName: string,
) {
  return connections
    .filter((connection) => connection.channel === channelName)
    .map((connection) => {
      const deploymentUse = connection.used_by.find((use) => use.kind === "deployment");
      const label = deploymentUse
        ? `${connection.name} (${t("deployments.channel.usedByDeployment", { name: deploymentUse.name })})`
        : connection.name;
      return { value: connection.id, label, disabled: Boolean(deploymentUse) };
    });
}

/** Dialog to create a widget, standalone page, API, or messaging channel deployment. */
export function AddDeploymentDialog({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateDeployment();
  const channels = useChannels();
  const connections = useConnections();
  const [selectedKind, setSelectedKind] = useState<string>("widget");
  const [connectionId, setConnectionId] = useState<string | null>(null);
  const channelName = selectedKind.startsWith("channel:") ? selectedKind.slice(8) : null;
  const connectionOptions = channelName
    ? buildConnectionOptions(t as never, connections.data ?? [], channelName)
    : [];
  const reset = () => {
    create.reset();
    setSelectedKind("widget");
    setConnectionId(null);
  };
  const submit = (form: FormData, close: () => void) => {
    const name = formText(form, "name").trim();
    const body = channelName
      ? { kind: "channel" as const, name, connection_id: connectionId }
      : { kind: selectedKind as Creatable, name };
    create.mutate({ path: { app_id: appId }, body }, { onSuccess: close });
  };

  return (
    <FormDialog
      label={t("deployments.add")}
      title={t("deployments.addTitle")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending || Boolean(channelName && !connectionId)}
      onOpen={reset}
      onSubmit={submit}
    >
      <SelectField
        name="kind"
        label={t("deployments.kind")}
        value={selectedKind}
        onValueChange={(next) => {
          setSelectedKind(next);
          setConnectionId(null);
        }}
        required
        options={buildKindOptions(t as never, channels.data ?? [])}
      />
      {channelName ? (
        <ChannelConnectionSelect
          options={connectionOptions}
          value={connectionId}
          onChange={setConnectionId}
        />
      ) : null}
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={128} />
      </Field>
    </FormDialog>
  );
}

function ChannelConnectionSelect({
  options,
  value,
  onChange,
}: {
  options: ReturnType<typeof buildConnectionOptions>;
  value: string | null;
  onChange: (next: string) => void;
}) {
  const { t } = useTranslation();
  if (options.length === 0) {
    return (
      <p className="text-xs text-muted">
        {t("deployments.channel.noConnections")}{" "}
        <Link href={ROUTES.connections} className="font-medium text-primary hover:underline">
          {t("connections.title")}
        </Link>
        .
      </p>
    );
  }
  return (
    <SelectField
      name="connection_id"
      label={t("deployments.channel.connectionLabel")}
      placeholder={t("deployments.channel.chooseConnection")}
      value={value}
      onValueChange={onChange}
      required
      options={options}
    />
  );
}
