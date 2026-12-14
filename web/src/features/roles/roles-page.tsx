"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Button, FormError, PageHeader, Panel, Skeleton } from "@/shared/ui";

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
  if (!roles.data) return <RolesWorkbenchSkeleton label={t("common.loading")} />;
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

function RolesWorkbenchSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="skeleton-reveal flex flex-col gap-6">
      <div className="flex flex-col gap-1.5">
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-4 w-80 max-w-full" />
      </div>
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="flex flex-col gap-4 rounded-panel border border-border bg-surface p-5">
          <div className="flex items-center justify-between">
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-8 w-24" />
          </div>
          <Skeleton className="h-52 w-full" />
          <div className="flex justify-between">
            <Skeleton className="h-3.5 w-40" />
            <Skeleton className="h-3.5 w-20" />
          </div>
        </div>
        <div className="flex min-h-[22rem] flex-col justify-between gap-4 rounded-panel border border-border bg-surface p-5">
          <div className="flex flex-col gap-3">
            <Skeleton className="h-5 w-28" />
            <Skeleton className="ml-auto h-9 w-3/4 rounded-xl" />
            <Skeleton className="h-16 w-5/6 rounded-xl" />
          </div>
          <Skeleton className="h-10 w-full rounded-xl" />
        </div>
      </div>
    </div>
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
