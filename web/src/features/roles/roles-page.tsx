"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Button, FormError, PageHeader, Panel, TableSkeleton } from "@/shared/ui";

import { AddRoleForm, RoleList } from "./role-list";
import { useRoles } from "./role-queries";
import { RoleWorkbench } from "./role-workbench";

/**
 * The app's Roles page. With one role the admin sees that role's prompt at once and meets the
 * idea of roles only when adding a second one; with none or several it lists them (spec UI-01).
 */
export function RolesPage({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const roles = useRoles(appId);

  if (roles.isError) return <FormError>{errorText(roles.error)}</FormError>;
  if (!roles.data) return <TableSkeleton rows={2} columns={4} label={t("common.loading")} />;
  const [only] = roles.data;
  if (roles.data.length !== 1 || !only) return <RoleList appId={appId} />;
  return (
    <>
      <PageHeader title={t("roles.singleTitle")} description={t("roles.singleDescription")} />
      <RoleWorkbench appId={appId} roleId={only.id}>
        <SecondRole appId={appId} />
      </RoleWorkbench>
    </>
  );
}

function SecondRole({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const [adding, setAdding] = useState(false);
  return (
    <Panel title={t("roles.secondTitle")} description={t("roles.secondDescription")}>
      {adding ? (
        <AddRoleForm appId={appId} />
      ) : (
        <div>
          <Button variant="secondary" onClick={() => setAdding(true)}>
            {t("roles.addSecond")}
          </Button>
        </div>
      )}
    </Panel>
  );
}
