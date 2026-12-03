"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { FormError, PageHeader, Panel } from "@/shared/ui";

import { useApps } from "./app-queries";
import { CreateAppDialog } from "./create-app-dialog";

export function AppsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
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
        {apps.data?.length === 0 ? <p className="text-sm text-muted">{t("apps.empty")}</p> : null}
        {apps.data?.length ? (
          <table className="w-full text-left text-sm">
            <thead className="text-muted">
              <tr>
                <th className="py-2 font-medium">{t("fields.name")}</th>
                <th className="py-2 font-medium">{t("apps.code")}</th>
                <th className="py-2 font-medium">{t("apps.created")}</th>
              </tr>
            </thead>
            <tbody>
              {apps.data.map((app) => (
                <tr key={app.id} className="border-t border-border">
                  <td className="py-2">
                    <Link
                      href={`/apps/${app.id}`}
                      className="font-medium text-primary hover:underline"
                    >
                      {app.name}
                    </Link>
                  </td>
                  <td className="py-2 font-mono">{app.app_code}</td>
                  <td className="py-2">{format.dateTime(app.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </Panel>
    </>
  );
}
