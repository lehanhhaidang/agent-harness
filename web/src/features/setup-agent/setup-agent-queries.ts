"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  getActiveConsoleDeploymentQueryKey,
  getSetupAgentOptions,
  getSetupAgentQueryKey,
  updateSetupAgentMutation,
} from "@/shared/api";

/** Whether the Setup Agent is on, its model, and whether it can answer (`ready`). */
export function useSetupAgent() {
  return useQuery(getSetupAgentOptions());
}

/** Turning it on or off changes which console deployment is active, so that query is read again too. */
export function useUpdateSetupAgent() {
  const queryClient = useQueryClient();
  return useMutation({
    ...updateSetupAgentMutation(),
    onSuccess: (data) => {
      queryClient.setQueryData(getSetupAgentQueryKey(), data);
      return queryClient.invalidateQueries({ queryKey: getActiveConsoleDeploymentQueryKey() });
    },
  });
}
