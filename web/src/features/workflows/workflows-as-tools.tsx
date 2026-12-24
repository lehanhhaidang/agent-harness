"use client";

import { WorkflowsAsToolsPage } from "@/features/tools";

import { useWorkflows } from "./workflow-queries";

/** The workspace's Tools tab for workflows that agents may start. */
export function WorkspaceWorkflowsAsToolsPage() {
  return <WorkflowsAsToolsPage workflows={useWorkflows().data ?? []} />;
}
