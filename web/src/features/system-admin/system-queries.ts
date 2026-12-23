"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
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
