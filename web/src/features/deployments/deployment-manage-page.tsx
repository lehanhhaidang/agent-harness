"use client";

import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { Breadcrumbs, Disclosure, FormError, PageHeader, PanelSkeleton } from "@/shared/ui";

import { useAppReadiness } from "../apps/app-readiness";
import { ConsoleDeploymentPanel } from "../apps/console-deployment-panel";
import { AnonymousAccess, HostSignIn, RoleMappingEditor, StandaloneAccess } from "./access";
import { ApiKeys } from "./api-keys";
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
  const list = `/apps/${appId}/deployments`;
  const crumbs = (label: string) => (
    <Breadcrumbs
      ariaLabel={t("nav.breadcrumb")}
      backHref={list}
      backLabel={t("deployments.back")}
      items={[{ label: t("appNav.deployments"), href: list }, { label }]}
    />
  );

  if (deployments.isError) return <FormError>{errorText(deployments.error)}</FormError>;
  if (!deployments.data) return <PanelSkeleton lines={4} />;
  if (
    deploymentId === "console" ||
    deployments.data.find((d) => d.id === deploymentId)?.kind === "console"
  ) {
    return (
      <>
        {crumbs(t("deployments.kinds.console"))}
        <ConsoleDeploymentPanel appId={appId} />
      </>
    );
  }
  const deployment = deployments.data.find((d) => d.id === deploymentId);
  if (!deployment) return <FormError>{t("deployments.notFound")}</FormError>;
  const firstWidget = deployments.data
    .filter((d) => d.kind === "widget")
    .sort((a, b) => a.created_at.localeCompare(b.created_at))[0];
  return (
    <>
      {crumbs(deployment.name)}
      <PageHeader title={deployment.name} description={t(`deployments.kinds.${deployment.kind}`)} />
      <BasicSections appId={appId} deployment={deployment} />
      <AdvancedSections
        appId={appId}
        deployment={deployment}
        deletable={firstWidget?.id !== deployment.id}
      />
    </>
  );
}

type Props = { appId: string; deployment: DeploymentResponse };

/** What a deployment needs to start: on/off, name, who may chat, and what to paste. */
function BasicSections({ appId, deployment }: Props) {
  return (
    <>
      <GeneralSettings deployment={deployment} />
      {deployment.kind === "widget" ? (
        <AnonymousAccess appId={appId} deployment={deployment} />
      ) : null}
      {deployment.kind === "standalone" ? (
        <StandaloneAccess appId={appId} deployment={deployment} />
      ) : null}
      {deployment.kind === "api" ? <ApiKeys appId={appId} deployment={deployment} /> : null}
      {deployment.kind === "standalone" ? (
        <StandaloneLink deployment={deployment} />
      ) : (
        <QuickStart deployment={deployment} />
      )}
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
      {hostSignIn ? <RoleMappingEditor appId={appId} deployment={deployment} /> : null}
      {hostSignIn ? <TokenSnippets deployment={deployment} /> : null}
      {hostSignIn ? <TokenInspector deployment={deployment} /> : null}
      {deployment.kind === "widget" ? <SiteKey deployment={deployment} /> : null}
      <LimitsPanel deployment={deployment} />
      <HistorySetting deployment={deployment} />
      {hostSignIn ? <CopyPromptPanel appId={appId} deployment={deployment} /> : null}
      {deletable ? <DeleteDeployment appId={appId} deployment={deployment} /> : null}
    </Disclosure>
  );
}
