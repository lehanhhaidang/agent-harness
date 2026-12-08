"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type AppResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { FormError, PageHeader, Panel, TableSkeleton } from "@/shared/ui";

import { useAppDeployments, useApps } from "./app-queries";
import { ReadinessBadge } from "./app-readiness";
import { CreateAppDialog } from "./create-app-dialog";

export function AppsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const apps = useApps();

  return (
    <>
      <PageHeader
        title={t("apps.title")}
        description={t("apps.description")}
        actions={<CreateAppDialog />}
      />
      <Panel title={t("apps.listTitle")}>
        <FormError>{apps.isError ? errorText(apps.error) : null}</FormError>
        {!apps.data && !apps.isError ? (
          <TableSkeleton rows={3} columns={3} label={t("common.loading")} />
        ) : null}
        {apps.data?.length === 0 ? <p className="text-sm text-muted">{t("apps.empty")}</p> : null}
        {apps.data?.length ? <AppsTable apps={apps.data} /> : null}
      </Panel>
    </>
  );
}

function AppsTable({ apps }: { apps: AppResponse[] }) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <thead className="text-muted">
          <tr>
            <th className="w-full py-2 pr-3 font-medium">{t("fields.name")}</th>
            <th className="py-2 pr-3 font-medium whitespace-nowrap">{t("readiness.column")}</th>
            <th className="py-2 pr-3 font-medium whitespace-nowrap">{t("apps.deploymentsOn")}</th>
            <th className="py-2 pr-3 font-medium whitespace-nowrap">{t("apps.code")}</th>
            <th className="py-2 font-medium whitespace-nowrap">{t("apps.created")}</th>
          </tr>
        </thead>
        <tbody>
          {apps.map((app) => (
            <tr key={app.id} className="border-t border-border">
              <td className="py-2 pr-3">
                <Link href={`/apps/${app.id}`} className="font-medium text-primary hover:underline">
                  {app.name}
                </Link>
              </td>
              <td className="py-2 pr-3">
                <ReadinessBadge appId={app.id} />
              </td>
              <td className="py-2 pr-3 tabular-nums">
                <EnabledDeployments appId={app.id} />
              </td>
              <td className="py-2 pr-3 font-mono whitespace-nowrap">{app.app_code}</td>
              <td className="py-2 tabular-nums whitespace-nowrap">
                {format.dateTime(app.created_at)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EnabledDeployments({ appId }: { appId: string }) {
  const deployments = useAppDeployments(appId);
  if (!deployments.data) return null;
  return <>{deployments.data.filter((deployment) => deployment.enabled).length}</>;
}
