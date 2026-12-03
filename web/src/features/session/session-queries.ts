"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  getMeOptions,
  getMeQueryKey,
  getSetupStatusOptions,
  getSetupStatusQueryKey,
  runSetupMutation,
  signInMutation,
  signOutMutation,
} from "@/shared/api";

export function useSetupStatus() {
  return useQuery(getSetupStatusOptions());
}

/** The signed-in admin. A 401 is an answer here ("not signed in"), so it is not retried. */
export function useMe() {
  return useQuery({ ...getMeOptions(), retry: false });
}

export function useRunSetup() {
  const queryClient = useQueryClient();
  return useMutation({
    ...runSetupMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: getSetupStatusQueryKey() }),
  });
}

export function useSignIn() {
  const queryClient = useQueryClient();
  return useMutation({
    ...signInMutation(),
    onSuccess: () => queryClient.resetQueries({ queryKey: getMeQueryKey() }),
  });
}

/** Signing out drops every cached response: none of it belongs to the next admin. */
export function useSignOut() {
  const queryClient = useQueryClient();
  return useMutation({
    ...signOutMutation(),
    onSettled: () => queryClient.clear(),
  });
}
