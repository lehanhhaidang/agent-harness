"use client";

import { ArrowRight } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { useApiErrorText, type WorkflowSummaryResponse } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  Badge,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  ListCard,
  ListCardSkeleton,
  PageHeader,
  formText,
} from "@/shared/ui";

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
        actions={<CreateWorkflowDialog />}
      />
      <FormError>{workflows.isError ? errorText(workflows.error) : null}</FormError>
      {!workflows.data && !workflows.isError ? (
        <ListCardSkeleton rows={3} label={t("common.loading")} />
      ) : null}
      {workflows.data?.length === 0 ? (
        <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
          {t("workflows.empty")}
        </p>
      ) : null}
      {workflows.data?.length ? <WorkflowList workflows={workflows.data} /> : null}
    </>
  );
}

function WorkflowList({ workflows }: { workflows: WorkflowSummaryResponse[] }) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <ListCard>
      {workflows.map((workflow) => (
        <Link
          key={workflow.id}
          href={`/workflows/${workflow.id}`}
          className="group flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 hover:bg-foreground/4"
        >
          <div className="flex min-w-0 flex-col gap-1">
            <span className="text-sm font-medium">{workflow.name}</span>
            <span className="text-xs text-muted">
              {workflow.published_version
                ? t("workflows.version", { version: workflow.published_version })
                : t("workflows.unpublished")}
              {workflow.next_run_at
                ? ` · ${t("workflows.nextRun", { at: format.dateTime(workflow.next_run_at) })}`
                : null}
            </span>
          </div>
          <div className="flex items-center gap-3">
            <Badge tone={workflow.enabled ? "success" : "neutral"}>
              {workflow.enabled ? t("workflows.on") : t("workflows.off")}
            </Badge>
            <ArrowRight
              size={15}
              aria-hidden="true"
              className="text-muted group-hover:text-foreground"
            />
          </div>
        </Link>
      ))}
    </ListCard>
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
