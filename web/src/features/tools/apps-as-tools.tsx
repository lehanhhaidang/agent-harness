"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useRoles } from "@/features/roles";
import { type AppResponse, type AppToolResponse, useApiErrorText } from "@/shared/api";
import {
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  Panel,
  SelectField,
  SkeletonLines,
  TextareaField,
} from "@/shared/ui";

import { useAppTools, useCreateAppTool, useDeleteAppTool, useUpdateAppTool } from "./tool-queries";
import { DeleteToolSource, UsedBy } from "./used-by";

/** Apps that other apps may ask. The caller passes the workspace's apps, which belong to the apps feature. */
export function AppsAsToolsPage({ apps }: { apps: AppResponse[] }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const tools = useAppTools();
  return (
    <Panel
      title={t("tools.tabs.apps")}
      description={t("tools.apps.description")}
      actions={<AppToolDialog apps={apps} />}
    >
      <FormError>{tools.isError ? errorText(tools.error) : null}</FormError>
      {!tools.data && !tools.isError ? <SkeletonLines label={t("common.loading")} /> : null}
      {tools.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("tools.apps.empty")}</p>
      ) : null}
      <ul className="flex flex-col">
        {tools.data?.map((tool) => (
          <AppToolRow key={tool.id} tool={tool} apps={apps} />
        ))}
      </ul>
    </Panel>
  );
}

function AppToolRow({ tool, apps }: { tool: AppToolResponse; apps: AppResponse[] }) {
  const { t } = useTranslation();
  const remove = useDeleteAppTool();
  return (
    <li className="flex flex-col gap-2 border-t border-border py-3 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{tool.name}</span>
        <code className="text-xs text-muted">{tool.tool_name}</code>
        <UsedBy source="app" id={tool.id} />
        <span className="ml-auto flex flex-wrap gap-2">
          <AppToolDialog apps={apps} tool={tool} />
          <DeleteToolSource
            source="app"
            id={tool.id}
            name={tool.name}
            remove={remove}
            onDelete={() => remove.mutate({ path: { tool_id: tool.id } })}
          />
        </span>
      </div>
      <p className="text-sm text-muted">
        {t("tools.apps.runsAs", { app: tool.app_name, role: tool.run_as_role })}
      </p>
      <p className="text-sm whitespace-pre-wrap text-muted">{tool.description}</p>
    </li>
  );
}

function AppToolDialog({ apps, tool }: { apps: AppResponse[]; tool?: AppToolResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateAppTool();
  const update = useUpdateAppTool();
  const save = tool ? update : create;
  const [appId, setAppId] = useState(tool?.app_id ?? "");
  return (
    <FormDialog
      label={t(tool ? "common.edit" : "tools.apps.add")}
      submitLabel={t("common.save")}
      variant={tool ? "secondary" : "primary"}
      title={t(tool ? "tools.apps.editTitle" : "tools.apps.addTitle")}
      cancelLabel={t("common.cancel")}
      pending={save.isPending}
      error={save.isError ? errorText(save.error) : null}
      onOpen={() => {
        save.reset();
        setAppId(tool?.app_id ?? "");
      }}
      onSubmit={(form, close) => {
        const body = {
          app_id: appId,
          run_as_role_id: formText(form, "role"),
          name: formText(form, "name").trim(),
          description: formText(form, "description").trim(),
        };
        const done = { onSuccess: close };
        if (tool) update.mutate({ path: { tool_id: tool.id }, body }, done);
        else create.mutate({ body }, done);
      }}
    >
      <SelectField
        label={t("tools.apps.app")}
        value={appId}
        onValueChange={setAppId}
        disabled={Boolean(tool)}
        required
        placeholder={t("tools.apps.chooseApp")}
        options={apps.map((app) => ({ value: app.id, label: app.name }))}
      />
      {appId ? <RoleField key={appId} appId={appId} value={tool?.run_as_role_id} /> : null}
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={60} defaultValue={tool?.name} />
      </Field>
      <TextareaField
        name="description"
        label={t("tools.modelDescription")}
        description={t("tools.apps.descriptionHint")}
        required
        maxLength={2000}
        defaultValue={tool?.description}
      />
    </FormDialog>
  );
}

function RoleField({ appId, value }: { appId: string; value: string | undefined }) {
  const { t } = useTranslation();
  const roles = useRoles(appId);
  if (!roles.data) return <SkeletonLines rows={1} label={t("common.loading")} />;
  return (
    <SelectField
      name="role"
      label={t("tools.apps.role")}
      description={t("tools.apps.roleHint")}
      required
      defaultValue={value ?? roles.data[0]?.id}
      options={roles.data.map((role) => ({ value: role.id, label: role.name }))}
    />
  );
}
