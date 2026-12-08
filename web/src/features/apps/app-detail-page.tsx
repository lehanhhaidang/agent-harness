"use client";

import { useTranslation } from "react-i18next";

import { AppKnowledgePanel } from "@/features/knowledge";
import { RoleList } from "@/features/roles";
import { UsagePanel } from "@/features/usage";
import { useApiErrorText } from "@/shared/api";
import { Breadcrumbs, FormError, PageHeader, PanelSkeleton, Skeleton } from "@/shared/ui";

import { useApp } from "./app-queries";
import { AppSettingsForm } from "./app-settings-form";
import { ConsoleDeploymentPanel } from "./console-deployment-panel";
import { StandaloneDeploymentPanel } from "./standalone-deployment-panel";
import { WidgetAccessPanel } from "./widget-access-panel";

export function AppDetailPage({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const app = useApp(appId);

  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref="/apps"
        backLabel={t("apps.back")}
        items={[
          { label: t("nav.apps"), href: "/apps" },
          { label: app.data ? app.data.name : <Skeleton className="h-4 w-28" /> },
        ]}
      />
      <FormError>{app.isError ? errorText(app.error) : null}</FormError>
      {!app.data && !app.isError ? (
        <div role="status" aria-label={t("common.loading")} className="flex flex-col gap-6">
          <Skeleton className="h-8 w-48" />
          <PanelSkeleton lines={2} />
          <PanelSkeleton lines={3} />
          <PanelSkeleton lines={4} />
        </div>
      ) : null}
      {app.data ? (
        <>
          <PageHeader title={app.data.name} />
          <WidgetAccessPanel app={app.data} />
          <ConsoleDeploymentPanel appId={appId} />
          <StandaloneDeploymentPanel appId={appId} />
          <RoleList appId={appId} />
          <AppKnowledgePanel appId={appId} />
          <AppSettingsForm app={app.data} />
          <UsagePanel appId={appId} />
        </>
      ) : null}
    </>
  );
}
