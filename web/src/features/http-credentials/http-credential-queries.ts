"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createHttpCredentialMutation,
  deleteHttpCredentialMutation,
  listHttpCredentialsOptions,
  listHttpCredentialsQueryKey,
  updateHttpCredentialMutation,
} from "@/shared/api";

export function useHttpCredentials() {
  return useQuery(listHttpCredentialsOptions());
}

function useRefresh() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: listHttpCredentialsQueryKey() });
}

export function useCreateHttpCredential() {
  return useMutation({ ...createHttpCredentialMutation(), onSuccess: useRefresh() });
}

export function useUpdateHttpCredential() {
  return useMutation({ ...updateHttpCredentialMutation(), onSuccess: useRefresh() });
}

export function useDeleteHttpCredential() {
  return useMutation({ ...deleteHttpCredentialMutation(), onSuccess: useRefresh() });
}
