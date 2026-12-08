"use client";

import { AppKnowledgePanel } from "@/features/knowledge";
import { RoleList } from "@/features/roles";
import { UsagePanel } from "@/features/usage";

import { ReadinessPanel } from "./app-readiness";
import { WithApp } from "./app-shell";
import { AppSettingsForm } from "./app-settings-form";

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

export function AppUsagePage({ appId }: { appId: string }) {
  return <UsagePanel appId={appId} />;
}

export function AppSettingsPage({ appId }: { appId: string }) {
  return <WithApp appId={appId}>{(app) => <AppSettingsForm app={app} parts={["name"]} />}</WithApp>;
}
