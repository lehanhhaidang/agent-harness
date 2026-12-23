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
  signUpMutation,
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

/**
 * The next account may own another workspace, and the last one may have left without signing out (an expired
 * session), so nothing it loaded stays in the cache.
 */
function useStartSession() {
  const queryClient = useQueryClient();
  return () => {
    queryClient.removeQueries({ type: "inactive" });
    return queryClient.resetQueries({ queryKey: getMeQueryKey() });
  };
}

export function useSignIn() {
  return useMutation({ ...signInMutation(), onSuccess: useStartSession() });
}

export function useSignUp() {
  return useMutation({ ...signUpMutation(), onSuccess: useStartSession() });
}

/** Signing out drops every cached response: none of it belongs to the next admin. */
export function useSignOut() {
  const queryClient = useQueryClient();
  return useMutation({
    ...signOutMutation(),
    onSettled: () => queryClient.clear(),
  });
}
