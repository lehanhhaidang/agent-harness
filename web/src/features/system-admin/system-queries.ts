"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addWorkspaceModelMutation,
  changeWorkspaceModelMutation,
  checkSystemCredentialMutation,
  createSystemCredentialMutation,
  deleteSystemCredentialMutation,
  getWorkspaceModelsOptions,
  getWorkspaceModelsQueryKey,
  listSystemCredentialsOptions,
  listSystemCredentialsQueryKey,
  listSystemProviderTypesOptions,
  removeWorkspaceModelMutation,
  getSystemLimitsOptions,
  getSystemLimitsQueryKey,
  getWorkspaceQuotasOptions,
  getWorkspaceQuotasQueryKey,
  saveSystemLimitsMutation,
  saveWorkspaceQuotasMutation,
  updateSystemCredentialMutation,
  type WorkspaceModelsResponse,
  getSetupStatusQueryKey,
  getSignUpSettingsOptions,
  getSignUpSettingsQueryKey,
  listSystemWorkspacesOptions,
  listSystemWorkspacesQueryKey,
  lockWorkspaceMutation,
  saveSignUpSettingsMutation,
} from "@/shared/api";

export const WORKSPACES_PER_PAGE = 20;

export function useSignUpSettings() {
  return useQuery(getSignUpSettingsOptions());
}

export function useSaveSignUpSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    ...saveSignUpSettingsMutation(),
    onSuccess: (settings) => {
      queryClient.setQueryData(getSignUpSettingsQueryKey(), settings);
      return queryClient.invalidateQueries({ queryKey: getSetupStatusQueryKey() });
    },
  });
}

export function useSystemWorkspaces(search: string, offset: number) {
  return useQuery({
    ...listSystemWorkspacesOptions({ query: { search, offset, limit: WORKSPACES_PER_PAGE } }),
    placeholderData: keepPreviousData,
  });
}

export function useLockWorkspace() {
  const queryClient = useQueryClient();
  return useMutation({
    ...lockWorkspaceMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listSystemWorkspacesQueryKey() }),
  });
}

export function useSystemProviderTypes() {
  return useQuery(listSystemProviderTypesOptions());
}

export function useSystemCredentials() {
  return useQuery(listSystemCredentialsOptions());
}

function useRefreshCredentials() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: listSystemCredentialsQueryKey() });
}

export function useCreateSystemCredential() {
  return useMutation({ ...createSystemCredentialMutation(), onSuccess: useRefreshCredentials() });
}

export function useUpdateSystemCredential() {
  return useMutation({ ...updateSystemCredentialMutation(), onSuccess: useRefreshCredentials() });
}

export function useDeleteSystemCredential() {
  return useMutation({ ...deleteSystemCredentialMutation(), onSuccess: useRefreshCredentials() });
}

export function useCheckSystemCredential() {
  return useMutation(checkSystemCredentialMutation());
}

export function useWorkspaceModels(workspaceId: string) {
  return useQuery(getWorkspaceModelsOptions({ path: { workspace_id: workspaceId } }));
}

function useShowWorkspaceModels(workspaceId: string) {
  const queryClient = useQueryClient();
  const refreshCredentials = useRefreshCredentials();
  return (models: WorkspaceModelsResponse) => {
    const key = getWorkspaceModelsQueryKey({ path: { workspace_id: workspaceId } });
    queryClient.setQueryData(key, models);
    return refreshCredentials();
  };
}

export function useAddWorkspaceModel(workspaceId: string) {
  const onSuccess = useShowWorkspaceModels(workspaceId);
  return useMutation({ ...addWorkspaceModelMutation(), onSuccess });
}

export function useChangeWorkspaceModel(workspaceId: string) {
  const onSuccess = useShowWorkspaceModels(workspaceId);
  return useMutation({ ...changeWorkspaceModelMutation(), onSuccess });
}

export function useRemoveWorkspaceModel(workspaceId: string) {
  const queryClient = useQueryClient();
  const refreshCredentials = useRefreshCredentials();
  return useMutation({
    ...removeWorkspaceModelMutation(),
    onSuccess: async () => {
      const key = getWorkspaceModelsQueryKey({ path: { workspace_id: workspaceId } });
      await Promise.all([queryClient.invalidateQueries({ queryKey: key }), refreshCredentials()]);
    },
  });
}

export function useSystemLimits() {
  return useQuery(getSystemLimitsOptions());
}

export function useSaveSystemLimits() {
  const queryClient = useQueryClient();
  return useMutation({
    ...saveSystemLimitsMutation(),
    onSuccess: (limits) => {
      queryClient.setQueryData(getSystemLimitsQueryKey(), limits);
      // Ceilings and quotas show on many pages of this workspace too.
      return queryClient.invalidateQueries();
    },
  });
}

export function useWorkspaceQuotas(workspaceId: string) {
  return useQuery({
    ...getWorkspaceQuotasOptions({ path: { workspace_id: workspaceId } }),
    refetchOnMount: "always",
  });
}

export function useSaveWorkspaceQuotas(workspaceId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    ...saveWorkspaceQuotasMutation(),
    onSuccess: (quotas) =>
      queryClient.setQueryData(
        getWorkspaceQuotasQueryKey({ path: { workspace_id: workspaceId } }),
        quotas,
      ),
  });
}
