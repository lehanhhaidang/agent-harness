"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createWorkflowMutation,
  deleteWorkflowMutation,
  getWorkflowOptions,
  getWorkflowQueryKey,
  getWorkflowWebhookOptions,
  getWorkflowWebhookQueryKey,
  listWorkflowsOptions,
  listWorkflowsQueryKey,
  listWorkflowVersionsOptions,
  listWorkflowVersionsQueryKey,
  publishWorkflowMutation,
  renameWorkflowMutation,
  restoreWorkflowVersionMutation,
  rotateWorkflowWebhookMutation,
  saveWorkflowDraftMutation,
  setWorkflowEnabledMutation,
  type WorkflowResponse,
} from "@/shared/api";

export function useWorkflows() {
  return useQuery(listWorkflowsOptions());
}

export function useWorkflow(workflowId: string) {
  return useQuery(getWorkflowOptions({ path: { workflow_id: workflowId } }));
}

export function useWorkflowVersions(workflowId: string) {
  return useQuery(listWorkflowVersionsOptions({ path: { workflow_id: workflowId } }));
}

export function useWorkflowWebhook(workflowId: string, enabled: boolean) {
  return useQuery({ ...getWorkflowWebhookOptions({ path: { workflow_id: workflowId } }), enabled });
}

/** Writes that return the whole workflow store it, and refresh the list (names, on/off, next run). */
function useStoreWorkflow() {
  const queryClient = useQueryClient();
  return (workflow: WorkflowResponse) => {
    queryClient.setQueryData(getWorkflowQueryKey({ path: { workflow_id: workflow.id } }), workflow);
    return queryClient.invalidateQueries({ queryKey: listWorkflowsQueryKey() });
  };
}

export function useCreateWorkflow() {
  const store = useStoreWorkflow();
  return useMutation({ ...createWorkflowMutation(), onSuccess: store });
}

export function useRenameWorkflow() {
  const store = useStoreWorkflow();
  return useMutation({ ...renameWorkflowMutation(), onSuccess: store });
}

export function useSetWorkflowEnabled() {
  const store = useStoreWorkflow();
  return useMutation({ ...setWorkflowEnabledMutation(), onSuccess: store });
}

export function useRestoreWorkflowVersion() {
  const store = useStoreWorkflow();
  return useMutation({ ...restoreWorkflowVersionMutation(), onSuccess: store });
}

/** The draft is saved as the admin edits; the cache keeps what the canvas holds, so no refetch. */
export function useSaveWorkflowDraft() {
  return useMutation(saveWorkflowDraftMutation());
}

export function usePublishWorkflow(workflowId: string) {
  const queryClient = useQueryClient();
  const path = { path: { workflow_id: workflowId } };
  return useMutation({
    ...publishWorkflowMutation(),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: getWorkflowQueryKey(path) }),
        queryClient.invalidateQueries({ queryKey: listWorkflowVersionsQueryKey(path) }),
        queryClient.invalidateQueries({ queryKey: listWorkflowsQueryKey() }),
      ]),
  });
}

export function useDeleteWorkflow() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteWorkflowMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listWorkflowsQueryKey() }),
  });
}

export function useRotateWorkflowWebhook(workflowId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    ...rotateWorkflowWebhookMutation(),
    onSuccess: (address) =>
      queryClient.setQueryData(
        getWorkflowWebhookQueryKey({ path: { workflow_id: workflowId } }),
        address,
      ),
  });
}
