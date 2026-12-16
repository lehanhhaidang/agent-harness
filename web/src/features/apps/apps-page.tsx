"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type AppResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { FormError, ListCard, ListCardSkeleton, PageHeader } from "@/shared/ui";

import { useAppDeployments, useApps } from "./app-queries";
import { ReadinessBadge, ReadinessDot } from "./app-readiness";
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
      <FormError>{apps.isError ? errorText(apps.error) : null}</FormError>
      {!apps.data && !apps.isError ? (
        <ListCardSkeleton rows={3} label={t("common.loading")} />
      ) : null}
      {apps.data?.length === 0 ? (
        <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
          {t("apps.empty")}
        </p>
      ) : null}
      {apps.data?.length ? <AppsList apps={apps.data} /> : null}
    </>
  );
}

function AppsList({ apps }: { apps: AppResponse[] }) {
  const format = useFormat();
  return (
    <ListCard>
      {apps.map((app) => (
        <Link
          key={app.id}
          href={`/agents/${app.id}`}
          className="group flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-foreground/4"
        >
          <div className="flex min-w-0 flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <ReadinessDot appId={app.id} />
              <span className="text-sm font-medium text-foreground">{app.name}</span>
              <code className="rounded bg-foreground/6 px-1.5 py-0.5 text-xs text-muted">
                {app.app_code}
              </code>
            </div>
            <div className="flex flex-wrap items-center gap-2 pl-4.5 text-xs text-muted">
              <EnabledDeployments appId={app.id} />
              <span aria-hidden="true">·</span>
              <span className="tabular-nums">{format.dateTime(app.created_at)}</span>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <ReadinessBadge appId={app.id} linked={false} />
            <ArrowRight
              size={15}
              aria-hidden="true"
              className="text-muted transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-foreground motion-reduce:transition-none"
            />
          </div>
        </Link>
      ))}
    </ListCard>
  );
}

function EnabledDeployments({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const deployments = useAppDeployments(appId);
  if (!deployments.data) return null;
  const count = deployments.data.filter((deployment) => deployment.enabled).length;
  return (
    <span className="tabular-nums">
      {t("apps.deploymentsOn")}: {count}
    </span>
  );
}
