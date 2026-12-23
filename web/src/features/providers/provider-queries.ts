"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addProviderModelMutation,
  checkConnectionMutation,
  checkCustomProviderMutation,
  createCustomProviderMutation,
  deleteCredentialsMutation,
  deleteCustomProviderMutation,
  getContextWindowOptions,
  getContextWindowQueryKey,
  getCredentialsOptions,
  getCredentialsQueryKey,
  getDefaultEmbeddingQueryKey,
  listEmbeddingProvidersQueryKey,
  listCustomProvidersOptions,
  listCustomProvidersQueryKey,
  listProvidersOptions,
  listProvidersQueryKey,
  removeProviderModelMutation,
  saveContextWindowMutation,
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

/** Saving or deleting changes the provider lists (`configured`), the stored values, and the default embedding. */
function useInvalidateProvider() {
  const queryClient = useQueryClient();
  return (provider: string) =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: listProvidersQueryKey() }),
      queryClient.invalidateQueries({ queryKey: getCredentialsQueryKey({ path: { provider } }) }),
      queryClient.invalidateQueries({ queryKey: listEmbeddingProvidersQueryKey() }),
      queryClient.invalidateQueries({ queryKey: getDefaultEmbeddingQueryKey() }),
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

/** Saves a model ID into a provider's dropdown list for this workspace. */
export function useAddProviderModel() {
  const invalidate = useInvalidateCustomProviders();
  return useMutation({
    ...addProviderModelMutation(),
    onSuccess: () => invalidate(),
  });
}

/** Removes a model ID from a provider's dropdown list for this workspace. */
export function useRemoveProviderModel() {
  const invalidate = useInvalidateCustomProviders();
  return useMutation({
    ...removeProviderModelMutation(),
    onSuccess: () => invalidate(),
  });
}

/** How many tokens a model accepts at once: entered by an admin, detected, or assumed. */
export function useContextWindow(provider: string, model: string) {
  return useQuery({
    ...getContextWindowOptions({ path: { provider }, query: { model } }),
    enabled: model !== "",
  });
}

export function useSaveContextWindow() {
  const queryClient = useQueryClient();
  return useMutation({
    ...saveContextWindowMutation(),
    onSuccess: (view, { path, body }) =>
      queryClient.setQueryData(
        getContextWindowQueryKey({ path, query: { model: body.model } }),
        view,
      ),
  });
}
