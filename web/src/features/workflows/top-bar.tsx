"use client";

import { Download, Ellipsis, History, Trash2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  apiErrorCode,
  type ProblemResponse,
  useApiErrorText,
  type WorkflowResponse,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  Button,
  DialogContent,
  DialogRoot,
  IconButton,
  MenuContent,
  MenuItem,
  MenuRoot,
  MenuSeparator,
  MenuTrigger,
  useToast,
} from "@/shared/ui";

import { copySteps } from "./clipboard";
import { Checklist } from "./checklist";
import type { Problem } from "./checks";
import type { Graph } from "./graph";
import { CopyButton } from "./copy-button";
import { ExportWorkflowDialog } from "./package-actions";
import { UnpublishedChanges } from "./unpublished-changes";
import type { SaveStatus } from "./use-autosave";
import { VersionsDialog } from "./versions-dialog";
import { WorkflowHeader } from "./workflow-header";
import { useDeleteWorkflow, usePublishWorkflow } from "./workflow-queries";
import { useWorkflowUses, WorkflowUses } from "./workflow-uses";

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
  onRestored: () => void;
};

/** The editor's bar: save state, Checklist, Publish, and everything less frequent behind "more". */
export function TopBar(props: TopBarProps) {
  const { t } = useTranslation();
  const { status, workflow } = props;
  const texts: Partial<Record<SaveStatus, string>> = {
    saving: t("common.saving"),
    saved: t("common.saved"),
  };
  return (
    <>
      <WorkflowHeader workflow={workflow} tab="editor" status={texts[status]}>
        <Checklist
          problems={props.problems}
          graph={props.graph}
          open={props.checklistOpen}
          onOpenChange={props.onChecklistOpen}
          onSelect={props.onSelect}
        />
        <UnpublishedChanges
          workflow={workflow}
          graph={props.graph}
          saving={status !== "idle" && status !== "saved"}
          onRestored={props.onRestored}
        />
        <PublishButton {...props} />
        <MoreMenu workflow={workflow} onRestored={props.onRestored} />
      </WorkflowHeader>
      <SaveProblem status={status} graph={props.graph} retry={props.retry} />
    </>
  );
}

function PublishButton(props: TopBarProps) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const { workflow, status, problems } = props;
  const publish = usePublishWorkflow(workflow.id);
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
    <Button disabled={publish.isPending || saving} onClick={tryPublish}>
      {t("workflows.publish")}
    </Button>
  );
}

/** A draft that could not be saved gets its own row: it needs a decision before anything else. */
function SaveProblem({
  status,
  graph,
  retry,
}: {
  status: SaveStatus;
  graph: Graph;
  retry: () => void;
}) {
  const { t } = useTranslation();
  if (status !== "error" && status !== "conflict") return null;
  const conflict = status === "conflict";
  // The canvas pastes these back after the reload. The trigger is not among them.
  const steps = copySteps(graph, new Set(graph.nodes.map((node) => node.key)));
  return (
    <div
      role="alert"
      className="flex shrink-0 flex-wrap items-center justify-center gap-x-4 gap-y-2 border-b border-danger/40 bg-danger/8 px-4 py-2 text-sm"
    >
      <span>{t(conflict ? "workflows.editor.conflict" : "workflows.saveFailed")}</span>
      <span className="flex gap-2">
        {conflict ? (
          <>
            {steps ? <CopyButton text={steps}>{t("workflows.editor.copy")}</CopyButton> : null}
            <Button variant="secondary" onClick={() => window.location.reload()}>
              {t("workflows.editor.reload")}
            </Button>
          </>
        ) : (
          <Button variant="secondary" onClick={retry}>
            {t("workflows.editor.retry")}
          </Button>
        )}
      </span>
    </div>
  );
}

type MoreDialog = "versions" | "export" | "delete";

function MoreMenu({
  workflow,
  onRestored,
}: {
  workflow: WorkflowResponse;
  onRestored: () => void;
}) {
  const { t } = useTranslation();
  const [dialog, setDialog] = useState<MoreDialog | null>(null);
  // The dialogs live outside the menu, which unmounts its items as soon as one is chosen.
  const control = (name: MoreDialog) => ({
    open: dialog === name,
    onOpenChange: (open: boolean) => setDialog(open ? name : null),
  });
  return (
    <>
      <MenuRoot>
        <MenuTrigger
          render={
            <IconButton label={t("workflows.canvas.more")}>
              <Ellipsis size={16} aria-hidden="true" />
            </IconButton>
          }
        />
        <MenuContent>
          <MenuItem icon={<History size={14} />} onClick={() => setDialog("versions")}>
            {t("workflows.versions")}
          </MenuItem>
          <MenuItem icon={<Download size={14} />} onClick={() => setDialog("export")}>
            {t("workflows.resources.export")}
          </MenuItem>
          <MenuSeparator />
          <MenuItem danger icon={<Trash2 size={14} />} onClick={() => setDialog("delete")}>
            {t("workflows.deleteWorkflow")}
          </MenuItem>
        </MenuContent>
      </MenuRoot>
      <VersionsDialog workflowId={workflow.id} onRestored={onRestored} {...control("versions")} />
      <ExportWorkflowDialog workflowId={workflow.id} {...control("export")} />
      <DeleteWorkflowDialog workflow={workflow} {...control("delete")} />
    </>
  );
}

/** Deletes the workflow with its versions and runs, after a confirmation, and goes back to the list. */
function DeleteWorkflowDialog({
  workflow,
  open,
  onOpenChange,
}: {
  workflow: WorkflowResponse;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const router = useRouter();
  const remove = useDeleteWorkflow();
  const uses = useWorkflowUses(workflow.id, open);
  if (uses.data?.length)
    return (
      <DialogRoot open={open} onOpenChange={onOpenChange}>
        <DialogContent
          title={t("apps.deleteBlockedTitle", { name: workflow.name })}
          description={t("apps.deleteBlockedHint")}
        >
          <WorkflowUses uses={uses.data} />
        </DialogContent>
      </DialogRoot>
    );
  return (
    <DialogRoot open={open && !uses.isPending} onOpenChange={onOpenChange}>
      <DialogContent
        title={t("workflows.deleteTitle", { name: workflow.name })}
        description={t("workflows.deleteDescription")}
      >
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={() => onOpenChange(false)}>
            {t("common.cancel")}
          </Button>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() =>
              remove.mutate(
                { path: { workflow_id: workflow.id } },
                {
                  onSuccess: () => router.push(ROUTES.workflows),
                  onError: (error) => toast.add({ title: errorText(error) }),
                },
              )
            }
          >
            {t("common.delete")}
          </Button>
        </div>
      </DialogContent>
    </DialogRoot>
  );
}
