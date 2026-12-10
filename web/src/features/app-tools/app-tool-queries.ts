"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type AppToolsResponse,
  attachToolMutation,
  detachToolMutation,
  editAttachedToolMutation,
  listAttachedToolsOptions,
  listAttachedToolsQueryKey,
  listAvailableToolsOptions,
  listAvailableToolsQueryKey,
  listToolUsesQueryKey,
  setToolLimitsMutation,
} from "@/shared/api";

export function useAttachedTools(appId: string) {
  return useQuery(listAttachedToolsOptions({ path: { app_id: appId } }));
}

/** Everything of the workspace that can be attached; asked for when the picker opens. */
export function useAvailableTools(appId: string) {
  return useQuery(listAvailableToolsOptions({ path: { app_id: appId } }));
}

function useInvalidate() {
  const queryClient = useQueryClient();
  return (appId: string) => {
    const path = { app_id: appId };
    return Promise.all(
      [
        listAttachedToolsQueryKey({ path }),
        listAvailableToolsQueryKey({ path }),
        listToolUsesQueryKey(),
      ].map((queryKey) => queryClient.invalidateQueries({ queryKey })),
    );
  };
}

export function useAttachTool() {
  const invalidate = useInvalidate();
  return useMutation({
    ...attachToolMutation(),
    onSuccess: (_data, { path }) => invalidate(path.app_id),
  });
}

export function useEditAttachedTool() {
  const invalidate = useInvalidate();
  return useMutation({
    ...editAttachedToolMutation(),
    onSuccess: (_data, { path }) => invalidate(path.app_id),
  });
}

export function useDetachTool() {
  const invalidate = useInvalidate();
  return useMutation({
    ...detachToolMutation(),
    onSuccess: (_data, { path }) => invalidate(path.app_id),
  });
}

export function useSetToolLimits() {
  const queryClient = useQueryClient();
  return useMutation({
    ...setToolLimitsMutation(),
    onSuccess: (tools: AppToolsResponse, { path }) =>
      queryClient.setQueryData(listAttachedToolsQueryKey({ path }), tools),
  });
}
