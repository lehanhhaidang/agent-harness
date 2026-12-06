"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useRoles } from "@/features/roles";
import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import {
  CheckboxField,
  FieldSkeleton,
  FormError,
  Panel,
  SelectField,
  useSaveIndicator,
} from "@/shared/ui";

import { useAppDeployments, useUpsertConsoleDeployment } from "./app-queries";

type ConsoleValues = {
  enabled: boolean;
  ownerRoleId: string;
  adminRoleId: string;
};

function readConsoleValues(deployments: readonly DeploymentResponse[] | undefined): ConsoleValues {
  const consoleDep = deployments?.find((item) => item.kind === "console");
  const ownerMap = consoleDep?.role_mappings.find((item) => item.external_role === "owner");
  const adminMap = consoleDep?.role_mappings.find((item) => item.external_role === "admin");
  return {
    enabled: consoleDep?.enabled ?? false,
    ownerRoleId: ownerMap?.role_id ?? "",
    adminRoleId: adminMap?.role_id ?? "",
  };
}

/** Configure whether this app powers the floating assistant inside the Admin UI (`ConsoleShell`). */
export function ConsoleDeploymentPanel({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const deployments = useAppDeployments(appId);
  const roles = useRoles(appId);
  const upsert = useUpsertConsoleDeployment();
  const indicator = useSaveIndicator();

  const server = readConsoleValues(deployments.data);
  const serverKey = `${server.enabled}:${server.ownerRoleId}:${server.adminRoleId}`;
  const [syncedKey, setSyncedKey] = useState(serverKey);
  const [draft, setDraft] = useState<ConsoleValues>(server);

  if (syncedKey !== serverKey) {
    setSyncedKey(serverKey);
    setDraft(server);
  }

  function commit(next: ConsoleValues) {
    setDraft(next);
    // Wait until at least one workspace role is mapped before saving an enabled console deployment.
    if (next.enabled && !next.ownerRoleId && !next.adminRoleId) return;
    if (
      next.enabled === server.enabled &&
      next.ownerRoleId === server.ownerRoleId &&
      next.adminRoleId === server.adminRoleId
    ) {
      return;
    }
    indicator.markSaving();
    upsert.mutate(
      {
        path: { app_id: appId },
        body: {
          enabled: next.enabled,
          owner_role_id: next.ownerRoleId || null,
          admin_role_id: next.adminRoleId || null,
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
      title={t("apps.consoleTitle")}
      description={t("apps.consoleHint")}
      saveState={indicator.status}
      savingLabel={t("common.saving")}
      savedLabel={t("common.saved")}
    >
      <CheckboxField
        name="console_enabled"
        label={t("apps.consoleEnabled")}
        checked={draft.enabled}
        onCheckedChange={(checked) => commit({ ...draft, enabled: checked })}
      />
      {loading ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <FieldSkeleton name="console_owner_role" label={t("apps.consoleOwnerRole")} />
          <FieldSkeleton name="console_admin_role" label={t("apps.consoleAdminRole")} />
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            name="console_owner_role"
            label={t("apps.consoleOwnerRole")}
            description={t("apps.consoleOwnerRoleHint")}
            value={draft.ownerRoleId}
            onValueChange={(ownerRoleId) => commit({ ...draft, ownerRoleId })}
            options={roleOptions}
          />
          <SelectField
            name="console_admin_role"
            label={t("apps.consoleAdminRole")}
            description={t("apps.consoleAdminRoleHint")}
            value={draft.adminRoleId}
            onValueChange={(adminRoleId) => commit({ ...draft, adminRoleId })}
            options={roleOptions}
          />
        </div>
      )}
      {draft.enabled && !draft.ownerRoleId && !draft.adminRoleId ? (
        <p className="text-xs text-muted">{t("apps.consoleRoleRequiredHint")}</p>
      ) : null}
      <FormError>{upsert.isError ? errorText(upsert.error) : null}</FormError>
    </Panel>
  );
}
