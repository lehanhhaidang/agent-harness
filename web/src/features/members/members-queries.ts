"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addAdminMutation,
  listMembersOptions,
  listMembersQueryKey,
  removeAdminMutation,
} from "@/shared/api";

export function useMembers() {
  return useQuery(listMembersOptions());
}

export function useAddAdmin() {
  const queryClient = useQueryClient();
  return useMutation({
    ...addAdminMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listMembersQueryKey() }),
  });
}

export function useRemoveAdmin() {
  const queryClient = useQueryClient();
  return useMutation({
    ...removeAdminMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listMembersQueryKey() }),
  });
}
