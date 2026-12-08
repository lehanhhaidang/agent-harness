"use client";

import { AppKnowledgePanel } from "@/features/knowledge";
import { RoleList } from "@/features/roles";
import { UsagePanel } from "@/features/usage";

import { ReadinessPanel } from "./app-readiness";
import { WithApp } from "./app-shell";
import { AppSettingsForm } from "./app-settings-form";
import { ConsoleDeploymentPanel } from "./console-deployment-panel";
import { StandaloneDeploymentPanel } from "./standalone-deployment-panel";
import { WidgetAccessPanel } from "./widget-access-panel";

/** The pages inside an app (spec P2-08 example 2). Each is one entry of the app navigation. */
export function AppOverviewPage({ appId }: { appId: string }) {
  return <ReadinessPanel appId={appId} />;
}

export function AppRolesPage({ appId }: { appId: string }) {
  return <RoleList appId={appId} />;
}

export function AppModelPage({ appId }: { appId: string }) {
  return (
    <WithApp appId={appId}>{(app) => <AppSettingsForm app={app} parts={["model"]} />}</WithApp>
  );
}

export function AppKnowledgePage({ appId }: { appId: string }) {
  return <AppKnowledgePanel appId={appId} />;
}

/** Until the Deployments cards arrive (spec P2-08 part 8c), the existing deployment panels live here. */
export function AppDeploymentsPage({ appId }: { appId: string }) {
  return (
    <WithApp appId={appId}>
      {(app) => (
        <>
          <WidgetAccessPanel app={app} />
          <AppSettingsForm app={app} parts={["widget"]} />
          <ConsoleDeploymentPanel appId={appId} />
          <StandaloneDeploymentPanel appId={appId} />
        </>
      )}
    </WithApp>
  );
}

export function AppUsagePage({ appId }: { appId: string }) {
  return <UsagePanel appId={appId} />;
}

export function AppSettingsPage({ appId }: { appId: string }) {
  return <WithApp appId={appId}>{(app) => <AppSettingsForm app={app} parts={["name"]} />}</WithApp>;
}
