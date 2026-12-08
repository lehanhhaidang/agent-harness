"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useRoles } from "@/features/roles";
import { type DeploymentResponse, type StandaloneAccessMode, useApiErrorText } from "@/shared/api";
import {
  CheckboxField,
  FieldSkeleton,
  FormError,
  Panel,
  SelectField,
  useSaveIndicator,
} from "@/shared/ui";

import { useAppDeployments, useUpsertStandaloneDeployment } from "./app-queries";

type StandaloneValues = {
  code: string | null;
  enabled: boolean;
  accessMode: StandaloneAccessMode;
  anonymousRoleId: string;
  ownerRoleId: string;
  adminRoleId: string;
  memberRoleId: string;
  historyEnabled: boolean;
};

function readStandaloneValues(
  deployments: readonly DeploymentResponse[] | undefined,
): StandaloneValues {
  const dep = deployments?.find((item) => item.kind === "standalone");
  const ownerMap = dep?.role_mappings.find((item) => item.external_role === "owner");
  const adminMap = dep?.role_mappings.find((item) => item.external_role === "admin");
  const memberMap = dep?.role_mappings.find((item) => item.external_role === "member");
  const accessMode: StandaloneAccessMode = dep?.anonymous_enabled === false ? "private" : "public";
  return {
    code: dep?.code ?? null,
    enabled: dep?.enabled ?? false,
    accessMode,
    anonymousRoleId: dep?.anonymous_role_id ?? "",
    ownerRoleId: ownerMap?.role_id ?? "",
    adminRoleId: adminMap?.role_id ?? "",
    memberRoleId: memberMap?.role_id ?? "",
    historyEnabled: dep?.history_enabled ?? true,
  };
}

/** Configure the app's primary `/s/{code}` standalone chat page (Public or Private). */
export function StandaloneDeploymentPanel({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const deployments = useAppDeployments(appId);
  const roles = useRoles(appId);
  const upsert = useUpsertStandaloneDeployment();
  const indicator = useSaveIndicator();

  const server = readStandaloneValues(deployments.data);
  const serverKey = [
    server.enabled,
    server.accessMode,
    server.anonymousRoleId,
    server.ownerRoleId,
    server.adminRoleId,
    server.memberRoleId,
    server.historyEnabled,
  ].join(":");
  const [syncedKey, setSyncedKey] = useState(serverKey);
  const [draft, setDraft] = useState<StandaloneValues>(server);

  if (syncedKey !== serverKey) {
    setSyncedKey(serverKey);
    setDraft(server);
  }

  function hasRequiredRoles(next: StandaloneValues): boolean {
    if (!next.enabled) return true;
    if (next.accessMode === "public") return Boolean(next.anonymousRoleId);
    return Boolean(next.ownerRoleId || next.adminRoleId || next.memberRoleId);
  }

  function commit(next: StandaloneValues) {
    setDraft(next);
    if (!hasRequiredRoles(next)) return;
    indicator.markSaving();
    upsert.mutate(
      {
        path: { app_id: appId },
        body: {
          enabled: next.enabled,
          access_mode: next.accessMode,
          anonymous_role_id: next.accessMode === "public" ? next.anonymousRoleId || null : null,
          owner_role_id: next.accessMode === "private" ? next.ownerRoleId || null : null,
          admin_role_id: next.accessMode === "private" ? next.adminRoleId || null : null,
          member_role_id: next.accessMode === "private" ? next.memberRoleId || null : null,
          history_enabled: next.historyEnabled,
        },
      },
      { onSuccess: indicator.markSaved, onError: indicator.markIdle },
    );
  }

  const roleOptions = [
    { value: "", label: t("apps.noRole") },
    ...(roles.data?.map((role) => ({ value: role.id, label: role.name })) ?? []),
  ];
  const loading = (!deployments.data && !deployments.isError) || (!roles.data && !roles.isError);

  return (
    <Panel
      title={t("apps.standaloneTitle")}
      description={t("apps.standaloneHint")}
      saveState={indicator.status}
      savingLabel={t("common.saving")}
      savedLabel={t("common.saved")}
      actions={
        server.code && server.enabled ? (
          <Link
            href={`/s/${server.code}`}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-8 items-center rounded-control border border-border bg-background px-3 text-sm font-medium hover:bg-surface"
          >
            {t("apps.standaloneOpen")}
          </Link>
        ) : undefined
      }
    >
      <CheckboxField
        name="standalone_enabled"
        label={t("apps.standaloneEnabled")}
        checked={draft.enabled}
        onCheckedChange={(enabled) => commit({ ...draft, enabled })}
      />
      {server.code ? <p className="font-mono text-xs text-muted">/s/{server.code}</p> : null}
      <SelectField
        name="standalone_access_mode"
        label={t("apps.standaloneAccessMode")}
        value={draft.accessMode}
        onValueChange={(value) => commit({ ...draft, accessMode: value as StandaloneAccessMode })}
        options={[
          { value: "public", label: t("apps.standalonePublic") },
          { value: "private", label: t("apps.standalonePrivate") },
        ]}
      />
      <StandaloneRoleFields
        loading={loading}
        draft={draft}
        roleOptions={roleOptions}
        onCommit={commit}
      />
      <CheckboxField
        name="standalone_history_enabled"
        label={t("apps.historyEnabled")}
        checked={draft.historyEnabled}
        onCheckedChange={(historyEnabled) => commit({ ...draft, historyEnabled })}
      />
      {!hasRequiredRoles(draft) ? (
        <p className="text-xs text-muted">{t("apps.standaloneRoleRequiredHint")}</p>
      ) : null}
      <FormError>{upsert.isError ? errorText(upsert.error) : null}</FormError>
    </Panel>
  );
}

function StandaloneRoleFields({
  loading,
  draft,
  roleOptions,
  onCommit,
}: {
  loading: boolean;
  draft: StandaloneValues;
  roleOptions: Array<{ value: string; label: string }>;
  onCommit: (next: StandaloneValues) => void;
}) {
  const { t } = useTranslation();
  if (loading) {
    return <FieldSkeleton name="standalone_role" label={t("apps.standaloneVisitorRole")} />;
  }
  if (draft.accessMode === "public") {
    return (
      <SelectField
        name="standalone_visitor_role"
        label={t("apps.standaloneVisitorRole")}
        description={t("apps.standaloneVisitorRoleHint")}
        value={draft.anonymousRoleId}
        onValueChange={(anonymousRoleId) => onCommit({ ...draft, anonymousRoleId })}
        options={roleOptions}
      />
    );
  }
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <SelectField
        name="standalone_owner_role"
        label={t("apps.consoleOwnerRole")}
        value={draft.ownerRoleId}
        onValueChange={(ownerRoleId) => onCommit({ ...draft, ownerRoleId })}
        options={roleOptions}
      />
      <SelectField
        name="standalone_admin_role"
        label={t("apps.consoleAdminRole")}
        value={draft.adminRoleId}
        onValueChange={(adminRoleId) => onCommit({ ...draft, adminRoleId })}
        options={roleOptions}
      />
      <SelectField
        name="standalone_member_role"
        label={t("apps.standaloneMemberRole")}
        description={t("apps.standaloneMemberRoleHint")}
        value={draft.memberRoleId}
        onValueChange={(memberRoleId) => onCommit({ ...draft, memberRoleId })}
        options={roleOptions}
      />
    </div>
  );
}
