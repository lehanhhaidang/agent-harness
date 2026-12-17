"use client";

import { Bot } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type AppResponse, type AppToolResponse, useApiErrorText } from "@/shared/api";
import {
  CardGrid,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  GRID_PANEL_CLASS,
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
      {tools.data?.length ? (
        <CardGrid>
          {tools.data.map((tool) => (
            <AppToolCard key={tool.id} tool={tool} apps={apps} />
          ))}
        </CardGrid>
      ) : null}
    </Panel>
  );
}

function AppToolCard({ tool, apps }: { tool: AppToolResponse; apps: AppResponse[] }) {
  const { t } = useTranslation();
  const remove = useDeleteAppTool();
  return (
    <div className={GRID_PANEL_CLASS}>
      <div className="flex items-start justify-between gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-control bg-foreground/6 text-foreground">
          <Bot size={18} aria-hidden="true" />
        </span>
        <code className="truncate text-xs text-muted">{tool.tool_name}</code>
      </div>
      <div className="flex min-w-0 flex-col gap-1">
        <span className="truncate text-sm font-medium text-foreground">{tool.name}</span>
        <span className="text-xs text-muted">{t("tools.apps.asks", { app: tool.app_name })}</span>
        <span className="line-clamp-3 text-xs whitespace-pre-wrap text-muted">
          {tool.description}
        </span>
        <UsedBy source="app" id={tool.id} />
      </div>
      <div className="mt-auto flex flex-wrap gap-2">
        <AppToolDialog apps={apps} tool={tool} />
        <DeleteToolSource
          source="app"
          id={tool.id}
          name={tool.name}
          remove={remove}
          onDelete={() => remove.mutate({ path: { tool_id: tool.id } })}
        />
      </div>
    </div>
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
