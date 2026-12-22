"use client";

import { ArrowRight, Workflow } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { TemplateSection } from "@/features/templates";
import { useApiErrorText, type WorkflowSummaryResponse } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  Badge,
  CardGrid,
  CardGridSkeleton,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  GRID_CARD_CLASS,
  PageHeader,
  formText,
} from "@/shared/ui";

import { ImportWorkflowButton } from "./package-actions";
import { useCreateWorkflow, useWorkflows } from "./workflow-queries";

/** The workspace's workflows (spec P4-06, item 1). */
export function WorkflowsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const workflows = useWorkflows();
  return (
    <>
      <PageHeader
        title={t("workflows.title")}
        description={t("workflows.description")}
        actions={
          <>
            <ImportWorkflowButton />
            <CreateWorkflowDialog />
          </>
        }
      />
      <FormError>{workflows.isError ? errorText(workflows.error) : null}</FormError>
      {!workflows.data && !workflows.isError ? (
        <CardGridSkeleton cards={3} label={t("common.loading")} />
      ) : null}
      {workflows.data?.length === 0 ? (
        <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
          {t("workflows.empty")}
        </p>
      ) : null}
      {workflows.data?.length ? <WorkflowGrid workflows={workflows.data} /> : null}
      <TemplateSection kind="workflow" />
    </>
  );
}

function WorkflowGrid({ workflows }: { workflows: WorkflowSummaryResponse[] }) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <CardGrid>
      {workflows.map((workflow) => (
        <Link key={workflow.id} href={`/workflows/${workflow.id}`} className={GRID_CARD_CLASS}>
          <div className="flex items-start justify-between gap-3">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-control bg-foreground/6 text-foreground">
              <Workflow size={18} aria-hidden="true" />
            </span>
            <Badge tone={workflow.enabled ? "success" : "neutral"}>
              {workflow.enabled ? t("workflows.on") : t("workflows.off")}
            </Badge>
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <span className="truncate text-sm font-medium text-foreground">{workflow.name}</span>
            {workflow.description ? (
              <span className="line-clamp-2 text-xs text-muted">{workflow.description}</span>
            ) : null}
          </div>
          <div className="mt-auto flex items-center justify-between gap-2 text-xs text-muted">
            <span className="truncate">
              {workflow.published_version
                ? t("workflows.version", { version: workflow.published_version })
                : t("workflows.unpublished")}
              {workflow.next_run_at
                ? ` · ${t("workflows.nextRun", { at: format.dateTime(workflow.next_run_at) })}`
                : null}
            </span>
            <ArrowRight
              size={15}
              aria-hidden="true"
              className="shrink-0 transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-foreground motion-reduce:transition-none"
            />
          </div>
        </Link>
      ))}
    </CardGrid>
  );
}

function CreateWorkflowDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const create = useCreateWorkflow();
  return (
    <FormDialog
      label={t("workflows.create")}
      title={t("workflows.create")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending}
      onOpen={create.reset}
      onSubmit={(form) =>
        create.mutate(
          { body: { name: formText(form, "name"), description: formText(form, "description") } },
          { onSuccess: (workflow) => router.push(`/workflows/${workflow.id}`) },
        )
      }
    >
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={100} />
      </Field>
      <Field label={t("workflows.descriptionField")}>
        <FieldControl name="description" maxLength={1000} />
      </Field>
    </FormDialog>
  );
}
