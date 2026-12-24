"use client";

import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addDeploymentSigningKeyMutation,
  createApiKeyMutation,
  createDeploymentMutation,
  deleteDeploymentMutation,
  deleteDeploymentSigningKeyMutation,
  getDeploymentWorkflowsOptions,
  getRateLimitsOptions,
  getRateLimitsQueryKey,
  listApiKeysOptions,
  listApiKeysQueryKey,
  listAppDeploymentsOptions,
  listAppDeploymentsQueryKey,
  listConnectionsQueryKey,
  listWorkflowBotsOptions,
  listWorkflowBotsQueryKey,
  listWorkflowToolsOptions,
  revokeApiKeyMutation,
  rotateDeploymentSiteKeyMutation,
  setDeploymentWorkflowsMutation,
  setRateLimitsMutation,
  updateDeploymentMutation,
  verifyDeploymentTokenMutation,
} from "@/shared/api";
import { operationKeyPrefix } from "@/shared/query";

const DEPLOYMENTS = operationKeyPrefix(listAppDeploymentsQueryKey({ path: { app_id: "" } }));
const RATE_LIMITS = operationKeyPrefix(getRateLimitsQueryKey({ path: { deployment_id: "" } }));

const WORKFLOW_BOTS = operationKeyPrefix(listWorkflowBotsQueryKey({ path: { workflow_id: "" } }));

/** Every list a deployment may be in: an agent's, or a workflow's. */
function refreshLists(queryClient: QueryClient) {
  return Promise.all([
    queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
    queryClient.invalidateQueries({ queryKey: WORKFLOW_BOTS }),
  ]);
}

/** The bots, widgets, and APIs that talk to a workflow. */
export function useWorkflowBots(workflowId: string) {
  return useQuery(listWorkflowBotsOptions({ path: { workflow_id: workflowId } }));
}

export function useDeployments(appId: string) {
  return useQuery(listAppDeploymentsOptions({ path: { app_id: appId } }));
}

/** Writes that change a deployment refresh every deployment list. */
export function useCreateDeployment() {
  const queryClient = useQueryClient();
  return useMutation({
    ...createDeploymentMutation(),
    onSuccess: () =>
      Promise.all([
        refreshLists(queryClient),
        queryClient.invalidateQueries({ queryKey: listConnectionsQueryKey() }),
      ]),
  });
}

export function useUpdateDeployment() {
  const queryClient = useQueryClient();
  return useMutation({
    ...updateDeploymentMutation(),
    onSuccess: () => refreshLists(queryClient),
  });
}

export function useDeleteDeployment() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteDeploymentMutation(),
    onSuccess: () =>
      Promise.all([
        refreshLists(queryClient),
        queryClient.invalidateQueries({ queryKey: listConnectionsQueryKey() }),
      ]),
  });
}

export function useRotateDeploymentSiteKey() {
  const queryClient = useQueryClient();
  return useMutation({
    ...rotateDeploymentSiteKeyMutation(),
    onSuccess: () => refreshLists(queryClient),
  });
}

export function useAddSigningKey() {
  const queryClient = useQueryClient();
  return useMutation({
    ...addDeploymentSigningKeyMutation(),
    onSuccess: () => refreshLists(queryClient),
  });
}

export function useDeleteSigningKey() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteDeploymentSigningKeyMutation(),
    onSuccess: () => refreshLists(queryClient),
  });
}

export function useVerifyToken() {
  return useMutation(verifyDeploymentTokenMutation());
}

export function useApiKeys(deploymentId: string) {
  return useQuery(listApiKeysOptions({ path: { deployment_id: deploymentId } }));
}

export function useCreateApiKey(deploymentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    ...createApiKeyMutation(),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({
          queryKey: listApiKeysQueryKey({ path: { deployment_id: deploymentId } }),
        }),
        refreshLists(queryClient),
      ]),
  });
}

export function useRevokeApiKey(deploymentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    ...revokeApiKeyMutation(),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({
          queryKey: listApiKeysQueryKey({ path: { deployment_id: deploymentId } }),
        }),
        refreshLists(queryClient),
      ]),
  });
}

export function useRateLimits(deploymentId: string) {
  return useQuery(getRateLimitsOptions({ path: { deployment_id: deploymentId } }));
}

export function useSetRateLimits() {
  const queryClient = useQueryClient();
  return useMutation({
    ...setRateLimitsMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: RATE_LIMITS }),
  });
}

export function useWorkflowTools() {
  return useQuery(listWorkflowToolsOptions());
}

export function useCallableWorkflows(deploymentId: string) {
  return useQuery(getDeploymentWorkflowsOptions({ path: { deployment_id: deploymentId } }));
}

export function useSetCallableWorkflows(deploymentId: string) {
  const queryClient = useQueryClient();
  const { queryKey } = getDeploymentWorkflowsOptions({ path: { deployment_id: deploymentId } });
  return useMutation({
    ...setDeploymentWorkflowsMutation(),
    onSuccess: (saved) => queryClient.setQueryData(queryKey, saved),
  });
}
