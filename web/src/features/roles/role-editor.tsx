"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields } from "@/features/providers";
import { type RoleResponse, useApiErrorText } from "@/shared/api";
import { FormError, Panel, PanelSkeleton, useSaveIndicator } from "@/shared/ui";

import { PromptEditor } from "./prompt-editor";
import { PromptHistory } from "./prompt-history";
import { usePrompt, useSetRoleModel } from "./role-queries";

/** A role's model, prompt draft, and published history; shared by the role page and the one-role Roles page. */
export function RoleEditor({ appId, roleId }: { appId: string; roleId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const prompt = usePrompt(roleId);
  // A rollback replaces the draft on the server; a new edition remounts the editor with it.
  const [edition, setEdition] = useState(0);

  if (prompt.isError) return <FormError>{errorText(prompt.error)}</FormError>;
  if (!prompt.data) {
    return (
      <div role="status" aria-label={t("common.loading")} className="flex flex-col gap-6">
        <PanelSkeleton lines={2} />
        <PanelSkeleton lines={6} />
      </div>
    );
  }
  return (
    <>
      <RoleModelForm appId={appId} role={prompt.data.role} />
      <PromptEditor key={edition} appId={appId} state={prompt.data} />
      <PromptHistory
        appId={appId}
        state={prompt.data}
        onRestored={() => setEdition((current) => current + 1)}
      />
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
