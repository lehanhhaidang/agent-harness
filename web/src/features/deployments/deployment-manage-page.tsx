"use client";

import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { Disclosure, FormError, PageHeader, Skeleton } from "@/shared/ui";

import { useAppReadiness } from "../apps/app-readiness";
import { AnonymousAccess, HostSignIn, StandaloneAccess } from "./access";
import { ApiKeys } from "./api-keys";
import { AppearanceSettings } from "./appearance-settings";
import { ChannelSettings } from "./channel-settings";
import {
  CopyPromptPanel,
  QuickStart,
  StandaloneLink,
  TokenInspector,
  TokenSnippets,
} from "./connect";
import { needsAttention, usesAdvancedSettings } from "./advanced-state";
import { useDeployments } from "./deployment-queries";
import { DeleteDeployment, GeneralSettings, HistorySetting } from "./general-settings";
import { LimitsPanel } from "./limits-panel";
import { SigningKeys } from "./signing-keys";
import { SiteKey } from "./site-key";

/** One deployment's Manage page: the basics up front, the rest folded under Advanced (spec P2-08 example 8, UI-01). */
export function DeploymentManagePage({
  appId,
  deploymentId,
}: {
  appId: string;
  deploymentId: string;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const deployments = useDeployments(appId);

  if (deployments.isError) return <FormError>{errorText(deployments.error)}</FormError>;
  if (!deployments.data) return <DeploymentManageSkeleton label={t("common.loading")} />;
  const deployment = deployments.data.find((d) => d.id === deploymentId && d.kind !== "console");
  if (!deployment) return <FormError>{t("deployments.notFound")}</FormError>;
  const firstWidget = deployments.data
    .filter((d) => d.kind === "widget")
    .sort((a, b) => a.created_at.localeCompare(b.created_at))[0];
  const kindLabel =
    deployment.kind === "channel" && deployment.channel
      ? t(`deployments.channelNames.${deployment.channel}`, {
          defaultValue: deployment.channel.charAt(0).toUpperCase() + deployment.channel.slice(1),
        })
      : t(`deployments.kinds.${deployment.kind}`);
  return (
    <>
      <PageHeader title={deployment.name} description={kindLabel} />
      <BasicSections deployment={deployment} />
      <AdvancedSections
        appId={appId}
        deployment={deployment}
        deletable={firstWidget?.id !== deployment.id && deployment.kind !== "channel"}
      />
    </>
  );
}

type Props = { appId: string; deployment: DeploymentResponse };

/** What a deployment needs to start: on/off, name, who may chat, and what to paste. */
function BasicSections({ deployment }: { deployment: DeploymentResponse }) {
  return (
    <>
      <GeneralSettings deployment={deployment} />
      {deployment.kind === "widget" ? <AnonymousAccess deployment={deployment} /> : null}
      {deployment.kind === "standalone" ? <StandaloneAccess deployment={deployment} /> : null}
      {deployment.kind === "api" ? <ApiKeys deployment={deployment} /> : null}
      {deployment.kind === "channel" ? <ChannelSettings deployment={deployment} /> : null}
      {deployment.kind === "widget" || deployment.kind === "standalone" ? (
        <AppearanceSettings deployment={deployment} />
      ) : null}
      {deployment.kind === "standalone" ? <StandaloneLink deployment={deployment} /> : null}
      {deployment.kind === "widget" || deployment.kind === "api" ? (
        <QuickStart deployment={deployment} />
      ) : null}
    </>
  );
}

/** Host sign-in, keys, limits, and tools for debugging; open by default once the admin uses them. */
function AdvancedSections({ appId, deployment, deletable }: Props & { deletable: boolean }) {
  const { t } = useTranslation();
  const readiness = useAppReadiness(appId);
  const hostSignIn = deployment.kind === "widget" || deployment.kind === "api";
  const used = usesAdvancedSettings(deployment);
  const attention = used && needsAttention(readiness.data, deployment.id);
  return (
    <Disclosure
      title={t("deployments.sections.advanced")}
      description={t("deployments.sections.advancedHint")}
      badge={attention ? t("deployments.sections.needsAttention") : undefined}
      defaultOpen={used}
    >
      {deployment.kind === "widget" ? <HostSignIn deployment={deployment} /> : null}
      {hostSignIn ? <SigningKeys deployment={deployment} /> : null}
      {hostSignIn ? <TokenSnippets deployment={deployment} /> : null}
      {hostSignIn ? <TokenInspector deployment={deployment} /> : null}
      {deployment.kind === "widget" ? <SiteKey deployment={deployment} /> : null}
      <LimitsPanel deployment={deployment} />
      <HistorySetting deployment={deployment} />
      {hostSignIn ? <CopyPromptPanel deployment={deployment} /> : null}
      {deletable ? <DeleteDeployment appId={appId} deployment={deployment} /> : null}
    </Disclosure>
  );
}

/** Skeleton matching the deployment manage page: header, General settings card, and Appearance card. */
function DeploymentManageSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="skeleton-reveal flex flex-col gap-6">
      <div className="flex flex-col gap-1.5">
        <Skeleton className="h-7 w-44" />
        <Skeleton className="h-4 w-28" />
      </div>
      <div className="flex flex-col gap-4 rounded-panel border border-border bg-surface p-5">
        <Skeleton className="h-5 w-28" />
        <div className="flex items-center gap-3">
          <Skeleton className="h-5 w-9 rounded-full" />
          <Skeleton className="h-4 w-24" />
        </div>
        <div className="flex flex-col gap-1.5">
          <Skeleton className="h-3.5 w-16" />
          <Skeleton className="h-9 w-full" />
        </div>
        <div className="flex flex-col gap-1.5">
          <Skeleton className="h-3.5 w-28" />
          <Skeleton className="h-20 w-full" />
        </div>
      </div>
      <div className="flex flex-col gap-4 rounded-panel border border-border bg-surface p-5">
        <div className="flex flex-col gap-1.5">
          <Skeleton className="h-5 w-32" />
          <Skeleton className="h-3.5 w-72 max-w-full" />
        </div>
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_18rem]">
          <div className="flex flex-col gap-3">
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
            <Skeleton className="h-9 w-full" />
          </div>
          <Skeleton className="h-56 w-full rounded-panel" />
        </div>
      </div>
    </div>
  );
}
