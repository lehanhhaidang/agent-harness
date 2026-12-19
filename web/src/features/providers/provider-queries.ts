"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  checkConnectionMutation,
  checkCustomProviderMutation,
  createCustomProviderMutation,
  deleteCredentialsMutation,
  deleteCustomProviderMutation,
  getCredentialsOptions,
  getCredentialsQueryKey,
  listCustomProvidersOptions,
  listCustomProvidersQueryKey,
  listProvidersOptions,
  listProvidersQueryKey,
  saveCredentialsMutation,
  updateCustomProviderMutation,
} from "@/shared/api";

export function useProviders() {
  return useQuery(listProvidersOptions());
}

export function useCustomProviders() {
  return useQuery(listCustomProvidersOptions());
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

function useInvalidateCustomProviders() {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: listProvidersQueryKey() }),
      queryClient.invalidateQueries({ queryKey: listCustomProvidersQueryKey() }),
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

export function useCreateCustomProvider() {
  const invalidate = useInvalidateCustomProviders();
  return useMutation({
    ...createCustomProviderMutation(),
    onSuccess: () => invalidate(),
  });
}

export function useUpdateCustomProvider() {
  const invalidate = useInvalidateCustomProviders();
  return useMutation({
    ...updateCustomProviderMutation(),
    onSuccess: () => invalidate(),
  });
}

export function useDeleteCustomProvider() {
  const invalidate = useInvalidateCustomProviders();
  return useMutation({
    ...deleteCustomProviderMutation(),
    onSuccess: () => invalidate(),
  });
}

/** Checks values without saving them; nothing is cached. */
export function useCheckConnection() {
  return useMutation(checkConnectionMutation());
}

/** Checks a custom OpenAI-compatible provider without saving changes. */
export function useCheckCustomProvider() {
  return useMutation(checkCustomProviderMutation());
}
