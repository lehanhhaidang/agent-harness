"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createWorkflowMutation,
  deleteWorkflowMutation,
  getWorkflowFormAddressOptions,
  getWorkflowFormAddressQueryKey,
  getWorkflowOptions,
  getWorkflowQueryKey,
  getWorkflowVersionOptions,
  getWorkflowWebhookOptions,
  getWorkflowWebhookQueryKey,
  listWorkflowsOptions,
  listWorkflowsQueryKey,
  listWorkflowVersionsOptions,
  listWorkflowVersionsQueryKey,
  publishWorkflowMutation,
  renameWorkflowMutation,
  restoreWorkflowVersionMutation,
  rotateWorkflowFormAddressMutation,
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

/** One published version. It never changes, so it is read once. */
export function useWorkflowVersion(workflowId: string, version: number | null | undefined) {
  return useQuery({
    ...getWorkflowVersionOptions({ path: { workflow_id: workflowId, version: version ?? 0 } }),
    enabled: version != null,
    staleTime: Infinity,
  });
}

export function useWorkflowWebhook(workflowId: string, enabled: boolean) {
  return useQuery({ ...getWorkflowWebhookOptions({ path: { workflow_id: workflowId } }), enabled });
}

export function useWorkflowForm(workflowId: string) {
  return useQuery(getWorkflowFormAddressOptions({ path: { workflow_id: workflowId } }));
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

/**
 * The draft is saved as the admin edits. The cached workflow takes the saved draft, so a canvas opened again
 * from the cache (back from Runs, after a restore) starts from what was saved, not from what was first loaded.
 */
export function useSaveWorkflowDraft() {
  const queryClient = useQueryClient();
  return useMutation({
    ...saveWorkflowDraftMutation(),
    onSuccess: (saved, variables) =>
      queryClient.setQueryData<WorkflowResponse>(
        getWorkflowQueryKey({ path: { workflow_id: variables.path.workflow_id } }),
        (old) =>
          old ? { ...old, draft: variables.body.graph, draft_updated_at: saved.updated_at } : old,
      ),
  });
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

export function useRotateWorkflowForm(workflowId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    ...rotateWorkflowFormAddressMutation(),
    onSuccess: (address) =>
      queryClient.setQueryData(
        getWorkflowFormAddressQueryKey({ path: { workflow_id: workflowId } }),
        address,
      ),
  });
}
