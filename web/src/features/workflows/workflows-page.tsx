"use client";

import { Workflow } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { TemplateDialog } from "@/features/templates";
import { type RunTrigger, useApiErrorText, type WorkflowSummaryResponse } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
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

import { EnabledSwitch } from "./enabled-switch";
import { ImportWorkflowButton } from "./package-actions";
import { RUN_TONES } from "./run-tones";
import { TRIGGER_ICONS } from "./triggers";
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
            <TemplateDialog kind="workflow" />
            <ImportWorkflowButton />
            <CreateWorkflowDialog />
          </>
        }
      />
      <FormError>{workflows.isError ? errorText(workflows.error) : null}</FormError>
      {!workflows.data && !workflows.isError ? (
        <ListCardSkeleton label={t("common.loading")} />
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
  return (
    <ListCard>
      {workflows.map((workflow) => (
        <WorkflowRow key={workflow.id} workflow={workflow} />
      ))}
    </ListCard>
  );
}

/** One line per workflow; the whole row opens it, apart from the switch. */
function WorkflowRow({ workflow }: { workflow: WorkflowSummaryResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <div className="relative flex items-center gap-4 px-4 py-2.5 text-sm hover:bg-foreground/4">
      <Workflow size={16} aria-hidden="true" className="shrink-0 text-muted" />
      <div className="flex min-w-0 flex-1 items-baseline gap-3">
        <Link
          href={ROUTES.workflow(workflow.id)}
          title={workflow.description || undefined}
          className="truncate font-medium after:absolute after:inset-0"
        >
          {workflow.name}
        </Link>
        <span className="shrink-0 text-xs text-muted">
          {workflow.published_version
            ? t("workflows.version", { version: workflow.published_version })
            : t("workflows.unpublished")}
        </span>
      </div>
      <Triggers kinds={workflow.triggers} />
      <LastRun workflow={workflow} />
      <span className="hidden w-48 shrink-0 text-right text-xs text-muted tabular-nums lg:block">
        {workflow.next_run_at
          ? t("workflows.canvas.nextRun", { at: format.dateTime(workflow.next_run_at) })
          : t("workflows.canvas.edited", { at: format.dateTime(workflow.updated_at) })}
      </span>
      <EnabledSwitch describe workflow={workflow} className="relative z-10 shrink-0" />
    </div>
  );
}

/** How the workflow starts, as icons that say their name on hover and to screen readers. */
function Triggers({ kinds }: { kinds: RunTrigger[] }) {
  const { t } = useTranslation();
  return (
    <span className="hidden w-16 shrink-0 items-center gap-2 text-muted sm:flex">
      {kinds.map((kind) => {
        const Icon = TRIGGER_ICONS[kind];
        const name = t(`workflows.triggers.${kind}`);
        return (
          <span key={kind} role="img" aria-label={name} title={name} className="relative z-10">
            <Icon size={14} aria-hidden="true" />
          </span>
        );
      })}
    </span>
  );
}

/** The newest run that was not a test, opening it in the workflow's runs. */
function LastRun({ workflow }: { workflow: WorkflowSummaryResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  const run = workflow.last_run;
  return (
    <span className="hidden w-56 shrink-0 text-xs text-muted tabular-nums md:block">
      {run ? (
        <Link
          href={ROUTES.workflowRuns(workflow.id, run.id)}
          aria-label={t("workflows.canvas.lastRun", {
            status: t(`workflows.states.${run.status}`),
            at: format.dateTime(run.created_at),
          })}
          className="relative z-10 inline-flex items-center gap-2 hover:text-foreground"
        >
          <Badge tone={RUN_TONES[run.status]}>{t(`workflows.states.${run.status}`)}</Badge>
          {format.dateTime(run.created_at)}
        </Link>
      ) : (
        t("workflows.canvas.neverRan")
      )}
    </span>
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
          { onSuccess: (workflow) => router.push(ROUTES.workflow(workflow.id)) },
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
