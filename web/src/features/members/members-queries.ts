"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addMemberMutation,
  listMembersOptions,
  listMembersQueryKey,
  removeMemberMutation,
  resetMemberPasswordMutation,
} from "@/shared/api";

export function useMembers() {
  return useQuery(listMembersOptions());
}

export function useAddMember() {
  const queryClient = useQueryClient();
  return useMutation({
    ...addMemberMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listMembersQueryKey() }),
  });
}

export function useRemoveMember() {
  const queryClient = useQueryClient();
  return useMutation({
    ...removeMemberMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listMembersQueryKey() }),
  });
}

export function useResetMemberPassword() {
  return useMutation(resetMemberPasswordMutation());
}
