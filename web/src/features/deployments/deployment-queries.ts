"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addDeploymentSigningKeyMutation,
  createApiKeyMutation,
  createDeploymentMutation,
  deleteDeploymentMutation,
  deleteDeploymentSigningKeyMutation,
  getRateLimitsOptions,
  listApiKeysOptions,
  listApiKeysQueryKey,
  listAppDeploymentsOptions,
  listRolesOptions,
  revokeApiKeyMutation,
  rotateDeploymentSiteKeyMutation,
  setDeploymentRoleMappingMutation,
  setRateLimitsMutation,
  updateDeploymentMutation,
  verifyDeploymentTokenMutation,
} from "@/shared/api";

const DEPLOYMENTS = [{ _id: "listAppDeployments" }];
const RATE_LIMITS = [{ _id: "getRateLimits" }];

export function useDeployments(appId: string) {
  return useQuery(listAppDeploymentsOptions({ path: { app_id: appId } }));
}

export function useAppRoles(appId: string) {
  return useQuery(listRolesOptions({ path: { app_id: appId } }));
}

/** Writes that change a deployment refresh every deployment list. */
export function useCreateDeployment() {
  const queryClient = useQueryClient();
  return useMutation({
    ...createDeploymentMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
  });
}

export function useUpdateDeployment() {
  const queryClient = useQueryClient();
  return useMutation({
    ...updateDeploymentMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
  });
}

export function useDeleteDeployment() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteDeploymentMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
  });
}

export function useRotateDeploymentSiteKey() {
  const queryClient = useQueryClient();
  return useMutation({
    ...rotateDeploymentSiteKeyMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
  });
}

export function useSetRoleMapping() {
  const queryClient = useQueryClient();
  return useMutation({
    ...setDeploymentRoleMappingMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
  });
}

export function useAddSigningKey() {
  const queryClient = useQueryClient();
  return useMutation({
    ...addDeploymentSigningKeyMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
  });
}

export function useDeleteSigningKey() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteDeploymentSigningKeyMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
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
        queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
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
        queryClient.invalidateQueries({ queryKey: DEPLOYMENTS }),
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
