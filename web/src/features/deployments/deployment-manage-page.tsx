"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, type ReadinessResponse, useApiErrorText } from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import { Disclosure, FormError, PageHeader, Skeleton } from "@/shared/ui";

import { useAppReadiness } from "../apps/app-readiness";
import { AnonymousAccess, HostSignIn, StandaloneAccess } from "./access";
import { ApiKeys } from "./api-keys";
import { CallableWorkflows } from "./callable-workflows";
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
import { useDeployments, useWorkflowBots } from "./deployment-queries";
import { DeleteDeployment, GeneralSettings, HistorySetting } from "./general-settings";
import { LimitsPanel } from "./limits-panel";
import { SigningKeys } from "./signing-keys";
import { SiteKey } from "./site-key";

/** One deployment's Manage page: the basics up front, the rest folded under Advanced, deleting last (spec P2-08 example 8, UI-01). */
export function DeploymentManagePage({
  appId,
  deploymentId,
}: {
  appId: string;
  deploymentId: string;
}) {
  const deployments = useDeployments(appId);
  const readiness = useAppReadiness(appId);
  return (
    <ManagePage
      deployments={deployments}
      deploymentId={deploymentId}
      readiness={readiness.data}
      backTo={ROUTES.agentDeployments(appId)}
    />
  );
}

/** The same page for a widget, an API, or a bot that talks to a workflow (spec W10-12). */
export function WorkflowDeploymentPage({
  workflowId,
  deploymentId,
}: {
  workflowId: string;
  deploymentId: string;
}) {
  const { t } = useTranslation();
  const backTo = ROUTES.workflow(workflowId);
  return (
    <>
      <Link href={backTo} className="text-sm text-primary hover:underline">
        {t("deployments.backToWorkflow")}
      </Link>
      <ManagePage
        deployments={useWorkflowBots(workflowId)}
        deploymentId={deploymentId}
        backTo={backTo}
      />
    </>
  );
}

function ManagePage({
  deployments,
  deploymentId,
  readiness,
  backTo,
}: {
  deployments: Pick<ReturnType<typeof useDeployments>, "data" | "error" | "isError">;
  deploymentId: string;
  readiness?: ReadinessResponse;
  /** Where to go once the deployment is deleted. */
  backTo: string;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();

  if (deployments.isError) return <FormError>{errorText(deployments.error)}</FormError>;
  if (!deployments.data) return <DeploymentManageSkeleton label={t("common.loading")} />;
  const deployment = deployments.data.find((d) => d.id === deploymentId && d.kind !== "console");
  if (!deployment) return <FormError>{t("deployments.notFound")}</FormError>;
  const kindLabel =
    deployment.kind === "channel" && deployment.channel
      ? t(`deployments.channelNames.${deployment.channel}`, {
          defaultValue: deployment.channel.charAt(0).toUpperCase() + deployment.channel.slice(1),
        })
      : t(`deployments.kinds.${deployment.kind}`);
  return (
    <>
      <PageHeader title={deployment.name} description={kindLabel} />
      <BasicSections deployment={deployment} backTo={backTo} />
      <AdvancedSections deployment={deployment} readiness={readiness} />
      {/* A channel is deleted by removing its bot, in its own settings. */}
      {deployment.kind === "channel" ? null : (
        <DeleteDeployment backTo={backTo} deployment={deployment} />
      )}
    </>
  );
}

/** What a deployment needs to start: on/off, name, who may chat, and what to paste. */
function BasicSections({ deployment, backTo }: { deployment: DeploymentResponse; backTo: string }) {
  return (
    <>
      <GeneralSettings deployment={deployment} />
      {deployment.kind === "widget" ? <AnonymousAccess deployment={deployment} /> : null}
      {deployment.kind === "standalone" ? <StandaloneAccess deployment={deployment} /> : null}
      {deployment.kind === "api" ? <ApiKeys deployment={deployment} /> : null}
      {deployment.kind === "api" ? <CallableWorkflows deploymentId={deployment.id} /> : null}
      {deployment.kind === "channel" ? (
        <ChannelSettings deployment={deployment} backTo={backTo} />
      ) : null}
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
function AdvancedSections({
  deployment,
  readiness,
}: {
  deployment: DeploymentResponse;
  readiness?: ReadinessResponse;
}) {
  const { t } = useTranslation();
  const hostSignIn = deployment.kind === "widget" || deployment.kind === "api";
  const used = usesAdvancedSettings(deployment);
  const attention = used && needsAttention(readiness, deployment.id);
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
