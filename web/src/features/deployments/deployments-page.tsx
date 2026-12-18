"use client";

import { ArrowRight, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import { cx, FormError, ListCard, ListCardSkeleton, PageHeader, Switch } from "@/shared/ui";

import { useAppReadiness } from "../apps/app-readiness";
import { AddDeploymentDialog } from "./add-deployment-dialog";
import { useDeployments, useUpdateDeployment } from "./deployment-queries";

export function deploymentHref(appId: string, deployment: DeploymentResponse): string {
  return ROUTES.agentDeployment(appId, deployment.id);
}

/** Every channel of the app as a divided list, with a dialog to add another channel. */
export function DeploymentsPage({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const deployments = useDeployments(appId);

  if (deployments.isError) return <FormError>{errorText(deployments.error)}</FormError>;
  if (!deployments.data) {
    return (
      <>
        <PageHeader title={t("appNav.deployments")} />
        <ListCardSkeleton rows={3} label={t("common.loading")} />
      </>
    );
  }
  // The Admin UI assistant is the Setup Agent since P4-03; an app's old console deployment is off and not shown.
  const listed = deployments.data.filter((deployment) => deployment.kind !== "console");

  return (
    <>
      <PageHeader title={t("appNav.deployments")} actions={<AddDeploymentDialog appId={appId} />} />
      {listed.length === 0 ? (
        <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
          {t("deployments.empty")}
        </p>
      ) : (
        <ListCard>
          {listed.map((deployment) => (
            <DeploymentRow key={deployment.id} appId={appId} deployment={deployment} />
          ))}
        </ListCard>
      )}
    </>
  );
}

function channelLabel(
  t: (key: string, options?: Record<string, unknown>) => string,
  channel: string | null | undefined,
): string {
  if (!channel) return t("deployments.kinds.channel");
  const fallback = channel.charAt(0).toUpperCase() + channel.slice(1);
  return t(`deployments.channelNames.${channel}`, { defaultValue: fallback });
}

function summary(
  t: (key: string, options?: Record<string, unknown>) => string,
  deployment: DeploymentResponse,
): string {
  switch (deployment.kind) {
    case "widget":
      return t("deployments.summary.widget", {
        count: deployment.allowed_origins.length,
        mode: deployment.anonymous_enabled ? t("deployments.anonymous") : t("deployments.signedIn"),
      });
    case "standalone":
      return `${ROUTES.standaloneChat(deployment.code)} · ${deployment.anonymous_enabled ? t("deployments.public") : t("deployments.private")}`;
    case "api":
      return t("deployments.summary.api");
    case "channel": {
      const settings = deployment.channel_settings;
      const parts = [channelLabel(t, deployment.channel)];
      if (settings) {
        parts.push(t(`deployments.channel.receiveModes.${settings.receive_mode}`));
        parts.push(t(`deployments.channel.states.${settings.connection_state}`));
      }
      return parts.join(" · ");
    }
    default:
      return deployment.enabled
        ? t("deployments.summary.consoleOn")
        : t("deployments.summary.consoleOff");
  }
}

function dotTone(hasIssue: boolean, enabled: boolean): string {
  if (hasIssue) return "bg-danger";
  return enabled ? "bg-success" : "bg-muted/35";
}

function DeploymentRow({ appId, deployment }: { appId: string; deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const readiness = useAppReadiness(appId);
  const failing = readiness.data?.checks.filter(
    (check) => check.subject.id === deployment.id && check.status !== "done",
  );
  const href = deploymentHref(appId, deployment);
  const hasIssue = Boolean(failing && failing.length > 0);
  const kindBadge =
    deployment.kind === "channel"
      ? channelLabel(t as never, deployment.channel)
      : t(`deployments.kinds.${deployment.kind}`);

  return (
    <div className="group flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-foreground/4">
      <Link href={href} className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            aria-hidden="true"
            className={cx("size-2 shrink-0 rounded-full", dotTone(hasIssue, deployment.enabled))}
          />
          <span className="truncate text-sm font-medium text-foreground">{deployment.name}</span>
          <span className="rounded bg-foreground/6 px-1.5 py-0.5 text-[11px] text-muted">
            {kindBadge}
          </span>
          {hasIssue && failing ? (
            <span className="text-xs font-medium text-danger">
              {t("readiness.toFix", { count: failing.length })}
            </span>
          ) : null}
        </div>
        <p className="pl-4.5 text-xs text-muted">{summary(t as never, deployment)}</p>
      </Link>
      <DeploymentRowActions deployment={deployment} href={href} />
    </div>
  );
}

function DeploymentRowActions({
  deployment,
  href,
}: {
  deployment: DeploymentResponse;
  href: string;
}) {
  const { t } = useTranslation();
  const update = useUpdateDeployment();
  const checked = update.isPending
    ? (update.variables?.body.enabled ?? deployment.enabled)
    : deployment.enabled;
  const toggle = (enabled: boolean) => {
    if (!update.isPending)
      update.mutate({ path: { deployment_id: deployment.id }, body: { enabled } });
  };
  return (
    <div className="flex items-center gap-2.5">
      {deployment.kind === "standalone" ? (
        <a
          href={ROUTES.standaloneChat(deployment.code)}
          target="_blank"
          rel="noreferrer"
          className="inline-flex h-8 items-center gap-1 rounded-control px-2.5 text-xs font-medium text-muted transition-colors hover:bg-foreground/5 hover:text-foreground"
        >
          {t("deployments.open")}
          <ExternalLink size={12} aria-hidden="true" />
        </a>
      ) : null}
      {deployment.kind === "console" ? null : (
        <Switch
          aria-label={t("deployments.enabled", { name: deployment.name })}
          checked={checked}
          onCheckedChange={toggle}
        />
      )}
      <Link
        href={href}
        className="inline-flex h-8 items-center gap-1 rounded-control px-2.5 text-xs font-medium text-muted transition-colors hover:bg-foreground/5 hover:text-foreground"
      >
        {t("deployments.manage")}
        <ArrowRight
          size={13}
          aria-hidden="true"
          className="transition-transform duration-150 group-hover:translate-x-0.5 motion-reduce:transition-none"
        />
      </Link>
    </div>
  );
}
