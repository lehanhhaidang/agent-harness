"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { Breadcrumbs, FormError, PageHeader, PanelSkeleton, type TabItem, Tabs } from "@/shared/ui";

import { ConsoleDeploymentPanel } from "../apps/console-deployment-panel";
import { ConnectTab } from "./connect-tab";
import { useDeployments } from "./deployment-queries";
import { IdentityTab } from "./identity-tab";
import { KeysTab } from "./keys-tab";
import { LimitsTab } from "./limits-tab";
import { SetupTab } from "./setup-tab";

/** One deployment's Manage page with fixed tabs; tabs that do not apply are hidden (spec P2-08 example 8). */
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
      <ManageTabs
        appId={appId}
        deployment={deployment}
        deletable={firstWidget?.id !== deployment.id}
      />
    </>
  );
}

function ManageTabs({
  appId,
  deployment,
  deletable,
}: {
  appId: string;
  deployment: DeploymentResponse;
  deletable: boolean;
}) {
  const { t } = useTranslation();
  const [tab, setTab] = useState("setup");
  const items: TabItem[] = [
    {
      value: "setup",
      label: t("deployments.tabs.setup"),
      content: <SetupTab appId={appId} deployment={deployment} deletable={deletable} />,
    },
    {
      value: "identity",
      label: t("deployments.tabs.identity"),
      content: <IdentityTab appId={appId} deployment={deployment} />,
    },
    ...(deployment.kind === "standalone"
      ? []
      : [
          {
            value: "keys",
            label: t("deployments.tabs.keys"),
            content: <KeysTab appId={appId} deployment={deployment} />,
          },
        ]),
    {
      value: "limits",
      label: t("deployments.tabs.limits"),
      content: <LimitsTab deployment={deployment} />,
    },
    {
      value: "connect",
      label: t("deployments.tabs.connect"),
      content: <ConnectTab appId={appId} deployment={deployment} />,
    },
  ];
  return (
    <Tabs items={items} value={tab} onValueChange={setTab} label={t("deployments.tabsLabel")} />
  );
}
