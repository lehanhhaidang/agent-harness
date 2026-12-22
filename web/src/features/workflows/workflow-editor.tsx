"use client";

import "@xyflow/react/dist/style.css";

import { ReactFlowProvider } from "@xyflow/react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { FormError, PanelSkeleton } from "@/shared/ui";

import { Editor } from "./editor-shell";
import type { Graph } from "./graph";
import { useWorkflow } from "./workflow-queries";

/** The workflow canvas (spec P4-06, items 2-6). */
export function WorkflowEditor({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const workflow = useWorkflow(workflowId);
  // Restoring a version replaces the draft the canvas holds: start the canvas again from it.
  const [revision, setRevision] = useState(0);
  if (workflow.isError)
    return (
      <div className="p-6">
        <FormError>{errorText(workflow.error)}</FormError>
      </div>
    );
  if (!workflow.data)
    return (
      <div className="p-6">
        <PanelSkeleton label={t("common.loading")} />
      </div>
    );
  if (
    workflow.data.draft.version !== 1 ||
    (workflow.data.draft as Graph).nodes.some(
      (n) => !workflow.data.catalog.some((d) => d.type === n.type && d.version === n.version),
    )
  )
    return (
      <div className="p-6">
        <FormError>{t("workflows.unavailable")}</FormError>
        <pre>{JSON.stringify(workflow.data.draft, null, 2)}</pre>
      </div>
    );
  return (
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <ReactFlowProvider>
        <Editor
          key={workflowId + revision}
          workflow={workflow.data}
          onRestored={() => setRevision((value) => value + 1)}
        />
      </ReactFlowProvider>
    </div>
  );
}
