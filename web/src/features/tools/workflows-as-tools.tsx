"use client";

import { Workflow } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  useApiErrorText,
  type WorkflowSummaryResponse,
  type WorkflowToolResponse,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  Badge,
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

import {
  useCreateWorkflowTool,
  useDeleteWorkflowTool,
  useUpdateWorkflowTool,
  useWorkflowTools,
} from "./tool-queries";
import { DeleteToolSource, UsedBy } from "./used-by";

type Workflows = { workflows: WorkflowSummaryResponse[] };

/** Workflows that agents may start (spec W10-02). The caller passes the workspace's workflows. */
export function WorkflowsAsToolsPage({ workflows }: Workflows) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const tools = useWorkflowTools();
  const offered = new Set(tools.data?.map((tool) => tool.workflow_id));
  return (
    <Panel
      title={t("tools.tabs.workflows")}
      description={t("tools.workflows.description")}
      actions={
        <WorkflowToolDialog workflows={workflows.filter((workflow) => !offered.has(workflow.id))} />
      }
    >
      <FormError>{tools.isError ? errorText(tools.error) : null}</FormError>
      {!tools.data && !tools.isError ? <SkeletonLines label={t("common.loading")} /> : null}
      {tools.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("tools.workflows.empty")}</p>
      ) : null}
      {tools.data?.length ? (
        <CardGrid>
          {tools.data.map((tool) => (
            <WorkflowToolCard key={tool.id} tool={tool} />
          ))}
        </CardGrid>
      ) : null}
    </Panel>
  );
}

function WorkflowToolCard({ tool }: { tool: WorkflowToolResponse }) {
  const { t } = useTranslation();
  const remove = useDeleteWorkflowTool();
  return (
    <div className={GRID_PANEL_CLASS}>
      <div className="flex items-start justify-between gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-control bg-foreground/6 text-foreground">
          <Workflow size={18} aria-hidden="true" />
        </span>
        <code className="truncate text-xs text-muted">{tool.tool_name}</code>
      </div>
      <div className="flex min-w-0 flex-col gap-1">
        <span className="truncate text-sm font-medium text-foreground">{tool.name}</span>
        <Link
          href={ROUTES.workflow(tool.workflow_id)}
          className="truncate text-xs text-primary hover:underline"
        >
          {t("tools.workflows.starts", { workflow: tool.workflow_name })}
        </Link>
        <span className="line-clamp-3 text-xs whitespace-pre-wrap text-muted">
          {tool.description}
        </span>
        {tool.ready ? null : (
          <span className="flex flex-col items-start gap-1 text-xs text-muted">
            <Badge tone="danger">{t("appTools.unavailable.workflow_off")}</Badge>
            {t("tools.workflows.notReady")}
          </span>
        )}
        <UsedBy source="workflow" id={tool.id} />
      </div>
      <div className="mt-auto flex flex-wrap gap-2">
        <WorkflowToolDialog tool={tool} workflows={[]} />
        <DeleteToolSource
          source="workflow"
          id={tool.id}
          name={tool.name}
          remove={remove}
          onDelete={() => remove.mutate({ path: { tool_id: tool.id } })}
        />
      </div>
    </div>
  );
}

function WorkflowToolDialog({ workflows, tool }: Workflows & { tool?: WorkflowToolResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateWorkflowTool();
  const update = useUpdateWorkflowTool();
  const save = tool ? update : create;
  const [workflowId, setWorkflowId] = useState("");
  return (
    <FormDialog
      label={t(tool ? "common.edit" : "tools.workflows.add")}
      submitLabel={t("common.save")}
      variant={tool ? "secondary" : "primary"}
      title={t(tool ? "tools.workflows.editTitle" : "tools.workflows.addTitle")}
      cancelLabel={t("common.cancel")}
      pending={save.isPending}
      error={save.isError ? errorText(save.error) : null}
      onOpen={() => {
        save.reset();
        setWorkflowId("");
      }}
      onSubmit={(form, close) => {
        const body = {
          name: formText(form, "name").trim(),
          description: formText(form, "description").trim(),
        };
        const done = { onSuccess: close };
        if (tool) update.mutate({ path: { tool_id: tool.id }, body }, done);
        else create.mutate({ body: { ...body, workflow_id: workflowId } }, done);
      }}
    >
      {tool ? null : (
        <SelectField
          label={t("tools.workflows.workflow")}
          value={workflowId}
          onValueChange={setWorkflowId}
          required
          placeholder={t("tools.workflows.chooseWorkflow")}
          options={workflows.map((workflow) => ({ value: workflow.id, label: workflow.name }))}
        />
      )}
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={60} defaultValue={tool?.name} />
      </Field>
      <TextareaField
        name="description"
        label={t("tools.modelDescription")}
        description={t("tools.workflows.descriptionHint")}
        required
        maxLength={2000}
        defaultValue={tool?.description}
      />
    </FormDialog>
  );
}
