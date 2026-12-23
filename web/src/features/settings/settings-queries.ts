"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  changePasswordMutation,
  getMeQueryKey,
  getUploadLimitsOptions,
  getUploadLimitsQueryKey,
  renameMeMutation,
  renameWorkspaceMutation,
  setUploadLimitsMutation,
} from "@/shared/api";

export function useRenameMe() {
  const queryClient = useQueryClient();
  return useMutation({
    ...renameMeMutation(),
    onSuccess: (me) => queryClient.setQueryData(getMeQueryKey(), me),
  });
}

export function useRenameWorkspace() {
  const queryClient = useQueryClient();
  return useMutation({
    ...renameWorkspaceMutation(),
    onSuccess: (me) => queryClient.setQueryData(getMeQueryKey(), me),
  });
}

export function useChangePassword() {
  return useMutation(changePasswordMutation());
}

export function useUploadLimits() {
  return useQuery(getUploadLimitsOptions());
}

export function useSetUploadLimits() {
  const queryClient = useQueryClient();
  return useMutation({
    ...setUploadLimitsMutation(),
    onSuccess: (limits) => queryClient.setQueryData(getUploadLimitsQueryKey(), limits),
  });
}
