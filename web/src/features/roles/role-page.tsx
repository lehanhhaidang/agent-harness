"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields } from "@/features/providers";
import { type RoleResponse, useApiErrorText } from "@/shared/api";
import {
  Breadcrumbs,
  FormError,
  PageHeader,
  Panel,
  PanelSkeleton,
  Skeleton,
  useSaveIndicator,
} from "@/shared/ui";

import { PromptEditor } from "./prompt-editor";
import { PromptHistory } from "./prompt-history";
import { usePrompt, useRoleApp, useSetRoleModel } from "./role-queries";

export function RolePage({ appId, roleId }: { appId: string; roleId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const app = useRoleApp(appId);
  const prompt = usePrompt(roleId);
  // A rollback replaces the draft on the server; a new edition remounts the editor with it.
  const [edition, setEdition] = useState(0);

  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref={`/apps/${appId}`}
        backLabel={t("roles.back")}
        items={[
          { label: t("nav.apps"), href: "/apps" },
          {
            label: app.data ? app.data.name : <Skeleton className="h-4 w-24" />,
            href: `/apps/${appId}`,
          },
          { label: prompt.data ? prompt.data.role.name : <Skeleton className="h-4 w-24" /> },
        ]}
      />
      <FormError>{prompt.isError ? errorText(prompt.error) : null}</FormError>
      {!prompt.data && !prompt.isError ? (
        <div role="status" aria-label={t("common.loading")} className="flex flex-col gap-6">
          <div className="flex flex-col gap-2">
            <Skeleton className="h-8 w-52" />
            <Skeleton className="h-4 w-32" />
          </div>
          <PanelSkeleton lines={2} />
          <PanelSkeleton lines={6} />
        </div>
      ) : null}
      {prompt.data ? (
        <RoleContent
          appId={appId}
          state={prompt.data}
          edition={edition}
          onRestored={() => setEdition((current) => current + 1)}
        />
      ) : null}
    </>
  );
}

function RoleContent({
  appId,
  state,
  edition,
  onRestored,
}: {
  appId: string;
  state: NonNullable<ReturnType<typeof usePrompt>["data"]>;
  edition: number;
  onRestored: () => void;
}) {
  const { t } = useTranslation();
  return (
    <>
      <PageHeader
        title={t("roles.roleTitle", { name: state.role.name })}
        description={
          state.published_version === null
            ? t("roles.notPublished")
            : t("roles.version", { version: state.published_version })
        }
      />
      <RoleModelForm appId={appId} role={state.role} />
      <PromptEditor key={edition} appId={appId} state={state} />
      <PromptHistory appId={appId} state={state} onRestored={onRestored} />
    </>
  );
}

function RoleModelForm({ appId, role }: { appId: string; role: RoleResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const setModel = useSetRoleModel(appId);
  const indicator = useSaveIndicator();

  return (
    <Panel
      title={t("roles.model")}
      description={t("roles.modelHint")}
      saveState={indicator.status}
      savingLabel={t("common.saving")}
      savedLabel={t("common.saved")}
    >
      <ModelChoiceFields
        value={role.model}
        emptyLabel={t("roles.appModel")}
        onCommit={(choice) => {
          indicator.markSaving();
          setModel.mutate(
            { path: { role_id: role.id }, body: choice },
            { onSuccess: indicator.markSaved, onError: indicator.markIdle },
          );
        }}
      />
      <FormError>{setModel.isError ? errorText(setModel.error) : null}</FormError>
    </Panel>
  );
}
