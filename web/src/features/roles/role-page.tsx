"use client";

import { useTranslation } from "react-i18next";

import { Breadcrumbs, PageHeader, Skeleton } from "@/shared/ui";

import { RoleEditor } from "./role-editor";
import { usePrompt } from "./role-queries";

export function RolePage({ appId, roleId }: { appId: string; roleId: string }) {
  const { t } = useTranslation();
  const prompt = usePrompt(roleId);
  const state = prompt.data;

  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref={`/apps/${appId}/roles`}
        backLabel={t("roles.back")}
        items={[
          { label: t("appNav.roles"), href: `/apps/${appId}/roles` },
          { label: state ? state.role.name : <Skeleton className="h-4 w-24" /> },
        ]}
      />
      {state ? (
        <PageHeader
          title={t("roles.roleTitle", { name: state.role.name })}
          description={
            state.published_version === null
              ? t("roles.notPublished")
              : t("roles.version", { version: state.published_version })
          }
        />
      ) : (
        <div className="flex flex-col gap-2">
          <Skeleton className="h-8 w-52" />
          <Skeleton className="h-4 w-32" />
        </div>
      )}
      <RoleEditor appId={appId} roleId={roleId} />
    </>
  );
}
