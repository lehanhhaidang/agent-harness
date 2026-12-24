"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import { listWorkflowUsesOptions, type WorkflowUseResponse } from "@/shared/api";
import { ROUTES } from "@/shared/routes";

/** What calls the workflow. Asked again each time, since it changes on other pages. */
export function useWorkflowUses(workflowId: string, enabled: boolean) {
  return useQuery({
    ...listWorkflowUsesOptions({ path: { workflow_id: workflowId } }),
    enabled,
    // A dialog waits for this answer; the server refuses a delete that must not happen anyway.
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
}

/** Reads the uses once, for a click that must know them before it acts. */
export function useReadWorkflowUses() {
  const queryClient = useQueryClient();
  return (workflowId: string) =>
    queryClient.fetchQuery({
      ...listWorkflowUsesOptions({ path: { workflow_id: workflowId } }),
      staleTime: 0,
    });
}

/** The agents and workflows that call a workflow, each a link to where it is used. */
export function WorkflowUses({ uses }: { uses: WorkflowUseResponse[] }) {
  const { t } = useTranslation();
  return (
    <ul className="flex max-h-48 flex-col gap-1 overflow-y-auto rounded-control border border-border bg-background px-3 py-2 text-sm">
      {uses.map((use) => (
        <li key={`${use.kind}-${use.id}`} className="flex flex-wrap items-baseline gap-x-2">
          <Link
            href={use.kind === "agent" ? ROUTES.agentTools(use.id) : ROUTES.workflow(use.id)}
            className="font-medium underline"
          >
            {use.name}
          </Link>
          <span className="text-xs text-muted">{t(`apps.deleteUses.${use.kind}`)}</span>
        </li>
      ))}
    </ul>
  );
}
