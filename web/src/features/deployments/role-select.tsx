"use client";

import { useTranslation } from "react-i18next";

import { SelectField } from "@/shared/ui";

import { useAppRoles } from "./deployment-queries";

/**
 * An app-role picker that shows each role's state (spec P2-08 example 8). Choosing a role whose prompt is not
 * published is allowed, with a warning: the policy is the admin's.
 */
export function RoleSelect({
  appId,
  name,
  label,
  description,
  value,
  onChange,
  allowNone = true,
}: {
  appId: string;
  name: string;
  label: string;
  description?: string;
  value: string | null;
  onChange: (roleId: string | null) => void;
  allowNone?: boolean;
}) {
  const { t } = useTranslation();
  const roles = useAppRoles(appId);
  const selected = roles.data?.find((role) => role.id === value);
  const options = [
    ...(allowNone ? [{ value: "", label: t("apps.noRole") }] : []),
    ...(roles.data ?? []).map((role) => ({
      value: role.id,
      label:
        role.published_version === null
          ? t("deployments.roleUnpublished", { name: role.name })
          : role.name,
    })),
  ];
  return (
    <div className="flex flex-col gap-1">
      <SelectField
        name={name}
        label={label}
        description={description}
        value={value ?? ""}
        onValueChange={(next) => onChange(next || null)}
        options={options}
      />
      {selected && selected.published_version === null ? (
        <p role="status" className="text-xs text-warning">
          {t("deployments.roleUnpublishedWarning")}
        </p>
      ) : null}
    </div>
  );
}
