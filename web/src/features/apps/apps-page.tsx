"use client";

import { ArrowRight, Bot } from "lucide-react";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type AppResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { TemplateSection } from "@/features/templates";
import { CardGrid, CardGridSkeleton, FormError, GRID_CARD_CLASS, PageHeader } from "@/shared/ui";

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
        <CardGridSkeleton cards={3} label={t("common.loading")} />
      ) : null}
      {apps.data?.length === 0 ? (
        <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
          {t("apps.empty")}
        </p>
      ) : null}
      {apps.data?.length ? <AppsGrid apps={apps.data} /> : null}
      <TemplateSection kind="agent" />
    </>
  );
}

function AppsGrid({ apps }: { apps: AppResponse[] }) {
  const format = useFormat();
  return (
    <CardGrid>
      {apps.map((app) => (
        <Link key={app.id} href={`/agents/${app.id}`} className={GRID_CARD_CLASS}>
          <div className="flex items-start justify-between gap-3">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-control bg-foreground/6 text-foreground">
              <Bot size={18} aria-hidden="true" />
            </span>
            <ReadinessBadge appId={app.id} linked={false} />
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <span className="flex items-center gap-2 text-sm font-medium text-foreground">
              <ReadinessDot appId={app.id} />
              <span className="truncate">{app.name}</span>
            </span>
            <span className="truncate text-xs text-muted">{app.model.model ?? "—"}</span>
          </div>
          <div className="mt-auto flex items-center justify-between gap-2 text-xs text-muted">
            <span className="flex flex-wrap items-center gap-2">
              <EnabledDeployments appId={app.id} />
              <span aria-hidden="true">·</span>
              <span className="tabular-nums">{format.dateTime(app.created_at)}</span>
            </span>
            <ArrowRight
              size={15}
              aria-hidden="true"
              className="shrink-0 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-foreground motion-reduce:transition-none"
            />
          </div>
        </Link>
      ))}
    </CardGrid>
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
