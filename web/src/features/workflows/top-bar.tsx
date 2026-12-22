"use client";

import { History, Play, Trash2, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import {
  apiErrorCode,
  type ProblemResponse,
  useApiErrorText,
  type WorkflowResponse,
} from "@/shared/api";
import { Button, ConfirmButton, Switch, useToast } from "@/shared/ui";

import type { Problem } from "./checks";
import { Checklist } from "./checklist";
import type { Graph } from "./graph";
import { ExportWorkflowButton } from "./package-actions";
import { RunDialog } from "./run-panel";
import type { SaveStatus } from "./use-autosave";
import { VersionsDialog } from "./versions-dialog";
import { useDeleteWorkflow, usePublishWorkflow, useSetWorkflowEnabled } from "./workflow-queries";

/** The problems a `422 invalid_workflow` lists, or null for any other error. */
function invalidWorkflowProblems(error: unknown): ProblemResponse[] | null {
  if (apiErrorCode(error) !== "invalid_workflow") return null;
  const problems = (error as { problems?: unknown }).problems;
  return Array.isArray(problems) ? (problems as ProblemResponse[]) : null;
}

export type TopBarProps = {
  workflow: WorkflowResponse;
  graph: Graph;
  status: SaveStatus;
  revision: string;
  retry: () => void;
  problems: Problem[];
  checklistOpen: boolean;
  onChecklistOpen: (open: boolean) => void;
  /** The admin tried to publish: every problem shows from now on. */
  onAttempt: () => void;
  /** Problems the API found on publish that the canvas did not. */
  onReported: (problems: ProblemResponse[]) => void;
  onSelect: (key: string) => void;
  onRun: (runId: string) => void;
  onRestored: () => void;
};

/** Name, save state, Checklist, Test run, Publish, Versions, Delete, Runs, and the on/off switch. */
export function TopBar(props: TopBarProps) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const { workflow, status, problems } = props;
  const publish = usePublishWorkflow(workflow.id);
  const enable = useSetWorkflowEnabled();
  const saving = status !== "idle" && status !== "saved";
  const tryPublish = () => {
    props.onAttempt();
    // Publishing is blocked here while the canvas finds problems; the Checklist shows them.
    if (problems.length) {
      props.onChecklistOpen(true);
      return;
    }
    publish.mutate(
      { path: { workflow_id: workflow.id }, query: { expected_draft_updated_at: props.revision } },
      {
        onSuccess: (version) =>
          toast.add({ title: t("workflows.published", { version: version.version }) }),
        onError: (error) => {
          const reported = invalidWorkflowProblems(error);
          if (reported) {
            props.onReported(reported);
            props.onChecklistOpen(true);
            return;
          }
          toast.add({ title: errorText(error) });
        },
      },
    );
  };
  return (
    <div className="flex flex-wrap items-center gap-3 border-b border-border bg-surface px-4 py-2">
      <Link href="/workflows" className="text-sm text-muted hover:text-foreground">
        {t("workflows.title")}
      </Link>
      <span aria-hidden="true" className="text-muted">
        /
      </span>
      <span className="text-sm font-semibold">{workflow.name}</span>
      <span role="status" className="text-xs text-muted">
        {
          {
            saving: t("common.saving"),
            saved: t("common.saved"),
            error: t("workflows.saveFailed"),
            idle: null,
            conflict: t("workflows.editor.conflict"),
          }[status]
        }
      </span>
      {status === "error" ? (
        <Button variant="secondary" onClick={props.retry}>
          {t("workflows.editor.retry")}
        </Button>
      ) : null}
      {status === "conflict" ? (
        <>
          <Button
            variant="secondary"
            onClick={() => navigator.clipboard.writeText(JSON.stringify(props.graph))}
          >
            {t("workflows.editor.copy")}
          </Button>
          <Button variant="secondary" onClick={() => window.location.reload()}>
            {t("workflows.editor.reload")}
          </Button>
        </>
      ) : null}
      <div className="ml-auto flex flex-wrap items-center gap-2">
        <ExportWorkflowButton workflowId={workflow.id} />
        <Checklist
          problems={problems}
          graph={props.graph}
          open={props.checklistOpen}
          onOpenChange={props.onChecklistOpen}
          onSelect={props.onSelect}
        />
        <RunDialog
          revision={props.revision}
          workflowId={workflow.id}
          graph={props.graph}
          disabled={saving}
          onStarted={props.onRun}
        >
          <Play size={14} aria-hidden="true" />
          {t("workflows.testRun")}
        </RunDialog>
        <Button variant="secondary" disabled={publish.isPending || saving} onClick={tryPublish}>
          <Upload size={14} aria-hidden="true" />
          {t("workflows.publish")}
        </Button>
        <VersionsDialog workflowId={workflow.id} onRestored={props.onRestored} />
        <DeleteWorkflowButton workflow={workflow} />
        <Link
          href={`/workflows/${workflow.id}/runs`}
          className="inline-flex items-center gap-1 text-sm text-muted hover:text-foreground"
        >
          <History size={14} aria-hidden="true" />
          {t("workflows.runs")}
        </Link>
        <label className="flex cursor-pointer items-center gap-2 text-sm">
          <Switch
            checked={workflow.enabled}
            disabled={enable.isPending}
            onCheckedChange={(enabled) =>
              enable.mutate(
                { path: { workflow_id: workflow.id }, body: { enabled } },
                { onError: (error) => toast.add({ title: errorText(error) }) },
              )
            }
          />
          {t(workflow.enabled ? "workflows.canvas.isOn" : "workflows.canvas.isOff")}
        </label>
      </div>
    </div>
  );
}

/** Deletes the workflow with its versions and runs, after a confirmation, and goes back to the list. */
function DeleteWorkflowButton({ workflow }: { workflow: WorkflowResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const router = useRouter();
  const remove = useDeleteWorkflow();
  return (
    <ConfirmButton
      variant="ghost"
      title={t("workflows.deleteTitle", { name: workflow.name })}
      description={t("workflows.deleteDescription")}
      confirmLabel={t("common.delete")}
      cancelLabel={t("common.cancel")}
      disabled={remove.isPending}
      onConfirm={() =>
        remove.mutate(
          { path: { workflow_id: workflow.id } },
          {
            onSuccess: () => router.push("/workflows"),
            onError: (error) => toast.add({ title: errorText(error) }),
          },
        )
      }
    >
      <Trash2 size={14} aria-hidden="true" />
      <span className="sr-only">{t("workflows.deleteWorkflow")}</span>
    </ConfirmButton>
  );
}
