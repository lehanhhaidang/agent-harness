"use client";

import { Wrench } from "lucide-react";
import { useState, type FormEvent, type MouseEvent } from "react";
import { useTranslation } from "react-i18next";

import {
  CredentialField,
  readCredentialValues,
  StoredSecrets,
  storedSecrets,
} from "@/features/providers";
import { type ToolPluginResponse, useApiErrorText } from "@/shared/api";
import {
  Badge,
  Button,
  CardGrid,
  CardGridSkeleton,
  ConfirmButton,
  FormError,
  SkeletonLines,
  useToast,
} from "@/shared/ui";

import {
  useCheckTool,
  useDeleteToolCredentials,
  useSaveToolCredentials,
  useToolCredentials,
  useToolPlugins,
} from "./tool-queries";
import { ToolSourceCard } from "./tool-card";
import { ToolRow } from "./tool-row";
import { UsedBy } from "./used-by";

/** The tools that ship with the product, one card per plugin; a card opens the plugin's tools and settings. */
export function BuiltInToolsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const plugins = useToolPlugins();
  return (
    <>
      <FormError>{plugins.isError ? errorText(plugins.error) : null}</FormError>
      {!plugins.data && !plugins.isError ? (
        <CardGridSkeleton cards={6} label={t("common.loading")} />
      ) : null}
      {plugins.data ? (
        <CardGrid>
          {plugins.data.map((plugin) => (
            <PluginCard key={plugin.name} plugin={plugin} />
          ))}
        </CardGrid>
      ) : null}
    </>
  );
}

function PluginCard({ plugin }: { plugin: ToolPluginResponse }) {
  const { t } = useTranslation();
  const needsCredentials = plugin.credential_schema.length > 0;
  return (
    <ToolSourceCard
      icon={Wrench}
      title={plugin.label}
      subtitle={plugin.description}
      toolCount={plugin.tools.length}
      badges={
        needsCredentials ? (
          <Badge tone={plugin.configured ? "success" : "warning"}>
            {t(plugin.configured ? "tools.configured" : "tools.needsCredentials")}
          </Badge>
        ) : null
      }
    >
      <PluginDetails plugin={plugin} />
    </ToolSourceCard>
  );
}

function PluginDetails({ plugin }: { plugin: ToolPluginResponse }) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const needsCredentials = plugin.credential_schema.length > 0;
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <UsedBy source="native" id={plugin.name} />
        {needsCredentials ? (
          <span className="ml-auto flex flex-wrap gap-2">
            <Button variant="secondary" disabled={editing} onClick={() => setEditing(true)}>
              {t(plugin.configured ? "common.edit" : "tools.configure")}
            </Button>
            {plugin.configured ? <DeleteCredentials plugin={plugin} /> : null}
          </span>
        ) : null}
      </div>
      {editing ? <CredentialsEditor plugin={plugin} onDone={() => setEditing(false)} /> : null}
      <ul className="flex flex-col">
        {plugin.tools.map((tool) => (
          <ToolRow key={tool.name} title={tool.label} tool={{ ...tool, source: "native" }} />
        ))}
      </ul>
    </>
  );
}

function DeleteCredentials({ plugin }: { plugin: ToolPluginResponse }) {
  const { t } = useTranslation();
  const remove = useDeleteToolCredentials();
  return (
    <ConfirmButton
      title={t("tools.deleteCredentialsTitle", { name: plugin.label })}
      description={t("tools.deleteCredentialsDescription")}
      confirmLabel={t("common.delete")}
      cancelLabel={t("common.cancel")}
      disabled={remove.isPending}
      onConfirm={() => remove.mutate({ path: { plugin: plugin.name } })}
    >
      {t("common.delete")}
    </ConfirmButton>
  );
}

function CredentialsEditor({ plugin, onDone }: { plugin: ToolPluginResponse; onDone: () => void }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const stored = useToolCredentials(plugin.name, plugin.configured);
  if (stored.isError) return <FormError>{errorText(stored.error)}</FormError>;
  if (plugin.configured && !stored.data) return <SkeletonLines label={t("common.loading")} />;
  return <CredentialsForm plugin={plugin} stored={stored.data?.values} onDone={onDone} />;
}

/** Masked secrets that are left as they are keep the stored ones. */
function CredentialsForm({
  plugin,
  stored,
  onDone,
}: {
  plugin: ToolPluginResponse;
  stored: Record<string, string> | undefined;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSaveToolCredentials();
  const check = useCheckTool();
  const path = { plugin: plugin.name };
  const read = (form: HTMLFormElement) =>
    readCredentialValues(new FormData(form), plugin.credential_schema);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate(
      { path, body: { values: read(event.currentTarget) } },
      {
        onSuccess: () => {
          toast.add({ title: t("tools.credentialsSaved", { name: plugin.label }) });
          onDone();
        },
      },
    );
  }

  function test(event: MouseEvent<HTMLButtonElement>) {
    const form = event.currentTarget.form;
    if (form?.reportValidity()) check.mutate({ path, body: { values: read(form) } });
  }

  const failed = check.data && !check.data.ok;
  return (
    <form
      onSubmit={submit}
      className="flex flex-col gap-4 rounded-control border border-border p-4"
    >
      <StoredSecrets {...storedSecrets(plugin.credential_schema, stored)}>
        {plugin.credential_schema.map((field) => (
          <CredentialField key={field.name} field={field} value={stored?.[field.name]} />
        ))}
      </StoredSecrets>
      <FormError>{check.isError ? errorText(check.error) : null}</FormError>
      <FormError>{failed ? t("tools.checkFailed") : null}</FormError>
      {check.data?.ok ? (
        <p role="status" className="text-sm text-success">
          {t("tools.checkOk")}
        </p>
      ) : null}
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" className="mr-auto" disabled={check.isPending} onClick={test}>
          {t("tools.check")}
        </Button>
        <Button variant="secondary" onClick={onDone}>
          {t("common.cancel")}
        </Button>
        <Button type="submit" disabled={save.isPending}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}
