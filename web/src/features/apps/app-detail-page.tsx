"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { AppKnowledgePanel } from "@/features/knowledge";
import { RoleList } from "@/features/roles";
import { UsagePanel } from "@/features/usage";
import { useApiErrorText } from "@/shared/api";
import { FormError, PageHeader } from "@/shared/ui";

import { useApp } from "./app-queries";
import { AppSettingsForm } from "./app-settings-form";
import { WidgetAccessPanel } from "./widget-access-panel";

export function AppDetailPage({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const app = useApp(appId);

  return (
    <>
      <Link href="/apps" className="text-sm text-primary hover:underline">
        {t("apps.back")}
      </Link>
      <FormError>{app.isError ? errorText(app.error) : null}</FormError>
      {app.data ? (
        <>
          <PageHeader title={app.data.name} />
          <WidgetAccessPanel app={app.data} />
          <RoleList appId={appId} />
          <AppKnowledgePanel appId={appId} />
          <AppSettingsForm app={app.data} />
          <UsagePanel appId={appId} />
        </>
      ) : null}
    </>
  );
}
