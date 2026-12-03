"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  checkConnectionMutation,
  deleteCredentialsMutation,
  getCredentialsOptions,
  getCredentialsQueryKey,
  listProvidersOptions,
  listProvidersQueryKey,
  saveCredentialsMutation,
} from "@/shared/api";

export function useProviders() {
  return useQuery(listProvidersOptions());
}

/** Stored credentials with secrets masked; only asked for configured providers. */
export function useCredentials(provider: string, enabled: boolean) {
  return useQuery({ ...getCredentialsOptions({ path: { provider } }), enabled });
}

/** Saving or deleting changes both the provider list (`configured`) and the stored values. */
function useInvalidateProvider() {
  const queryClient = useQueryClient();
  return (provider: string) =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: listProvidersQueryKey() }),
      queryClient.invalidateQueries({ queryKey: getCredentialsQueryKey({ path: { provider } }) }),
    ]);
}

export function useSaveCredentials() {
  const invalidate = useInvalidateProvider();
  return useMutation({
    ...saveCredentialsMutation(),
    onSuccess: (_data, variables) => invalidate(variables.path.provider),
  });
}

export function useDeleteCredentials() {
  const invalidate = useInvalidateProvider();
  return useMutation({
    ...deleteCredentialsMutation(),
    onSuccess: (_data, variables) => invalidate(variables.path.provider),
  });
}

/** Checks values without saving them; nothing is cached. */
export function useCheckConnection() {
  return useMutation(checkConnectionMutation());
}
