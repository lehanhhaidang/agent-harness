"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields, readModelChoice } from "@/features/providers";
import { type RoleResponse, useApiErrorText } from "@/shared/api";
import { Button, FormError, PageHeader, Panel, useToast } from "@/shared/ui";

import { PromptEditor } from "./prompt-editor";
import { PromptHistory } from "./prompt-history";
import { usePrompt, useSetRoleModel } from "./role-queries";

export function RolePage({ appId, roleId }: { appId: string; roleId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const prompt = usePrompt(roleId);
  // A rollback replaces the draft on the server; a new edition remounts the editor with it.
  const [edition, setEdition] = useState(0);

  return (
    <>
      <Link href={`/apps/${appId}`} className="text-sm text-primary hover:underline">
        {t("roles.back")}
      </Link>
      <FormError>{prompt.isError ? errorText(prompt.error) : null}</FormError>
      {prompt.data ? (
        <>
          <PageHeader
            title={t("roles.roleTitle", { name: prompt.data.role.name })}
            description={
              prompt.data.published_version === null
                ? t("roles.notPublished")
                : t("roles.version", { version: prompt.data.published_version })
            }
          />
          <RoleModelForm appId={appId} role={prompt.data.role} />
          <PromptEditor key={edition} appId={appId} state={prompt.data} />
          <PromptHistory
            appId={appId}
            state={prompt.data}
            onRestored={() => setEdition((current) => current + 1)}
          />
        </>
      ) : null}
    </>
  );
}

function RoleModelForm({ appId, role }: { appId: string; role: RoleResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const setModel = useSetRoleModel(appId);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setModel.mutate(
      { path: { role_id: role.id }, body: readModelChoice(new FormData(event.currentTarget)) },
      { onSuccess: () => toast.add({ title: t("roles.modelSaved") }) },
    );
  }

  return (
    <Panel title={t("roles.model")} description={t("roles.modelHint")}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <ModelChoiceFields value={role.model} emptyLabel={t("roles.appModel")} />
        <FormError>{setModel.isError ? errorText(setModel.error) : null}</FormError>
        <div className="flex justify-end">
          <Button type="submit" variant="secondary" disabled={setModel.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
