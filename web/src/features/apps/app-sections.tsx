"use client";

import { AppToolsSection } from "@/features/app-tools";
import { AuditLogPage } from "@/features/audit";
import { ConversationsPage } from "@/features/conversations";
import { AppKnowledgePanel } from "@/features/knowledge";
import { PromptPage } from "@/features/prompt";
import { AppsAsToolsPage } from "@/features/tools";
import { UsagePanel } from "@/features/usage";

import { useApps } from "./app-queries";
import { ReadinessPanel } from "./app-readiness";
import { WithApp } from "./app-shell";
import { AppSettingsForm } from "./app-settings-form";
import { DeleteAppPanel } from "./delete-app";

/** The pages inside an app (spec P2-08 example 2). Each is one entry of the app navigation. */
export function AppOverviewPage({ appId }: { appId: string }) {
  return <ReadinessPanel appId={appId} />;
}

export function AppPromptPage({ appId }: { appId: string }) {
  return <PromptPage appId={appId} />;
}

export function AppModelPage({ appId }: { appId: string }) {
  return (
    <WithApp appId={appId}>{(app) => <AppSettingsForm app={app} parts={["model"]} />}</WithApp>
  );
}

export function AppKnowledgePage({ appId }: { appId: string }) {
  return <AppKnowledgePanel appId={appId} />;
}

export function AppToolsPage({ appId }: { appId: string }) {
  return <WithApp appId={appId}>{(app) => <AppToolsSection app={app} />}</WithApp>;
}

/** The workspace's Tools tab for apps that other apps may ask. */
export function WorkspaceAppsAsToolsPage() {
  return <AppsAsToolsPage apps={useApps().data ?? []} />;
}

export function WorkspaceAuditLogPage() {
  return <AuditLogPage apps={useApps().data ?? []} />;
}

export function AppConversationsPage({ appId }: { appId: string }) {
  return <ConversationsPage appId={appId} />;
}

export function AppUsagePage({ appId }: { appId: string }) {
  return <UsagePanel appId={appId} />;
}

export function AppSettingsPage({ appId }: { appId: string }) {
  return (
    <WithApp appId={appId}>
      {(app) => (
        <>
          <AppSettingsForm app={app} parts={["name"]} />
          <DeleteAppPanel app={app} />
        </>
      )}
    </WithApp>
  );
}
