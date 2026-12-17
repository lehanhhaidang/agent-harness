"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type AppToolsResponse,
  attachTool,
  attachToolMutation,
  type AvailableToolResponse,
  detachToolMutation,
  editAttachedToolMutation,
  listAppDeploymentsOptions,
  listAttachedToolsOptions,
  listAttachedToolsQueryKey,
  listAvailableToolsOptions,
  listAvailableToolsQueryKey,
  listToolUsesQueryKey,
  setToolLimitsMutation,
} from "@/shared/api";

/**
 * Whether a turned-on deployment of the agent lets visitors in without signing in (a widget's anonymous access or a
 * public chat page): they cannot confirm calls themselves, so an admin approves.
 */
export function useAdmitsVisitors(appId: string): boolean {
  const deployments = useQuery(listAppDeploymentsOptions({ path: { app_id: appId } }));
  return (deployments.data ?? []).some((d) => d.enabled && d.anonymous_enabled);
}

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

export type BulkAttachResult = {
  attached: string[];
  failed: { tool: string; error: unknown }[];
};

/** Attaches several tools with their suggested policies, returning which succeeded and which failed. */
export function useAttachTools() {
  const invalidate = useInvalidate();
  return useMutation({
    mutationFn: async ({
      appId,
      tools,
    }: {
      appId: string;
      tools: AvailableToolResponse[];
    }): Promise<BulkAttachResult> => {
      const attached: string[] = [];
      const failed: { tool: string; error: unknown }[] = [];
      for (const item of tools) {
        try {
          await attachTool({
            path: { app_id: appId },
            body: { tool: item.tool, policy: item.suggested_policy },
            throwOnError: true,
          });
          attached.push(item.tool);
        } catch (error) {
          failed.push({ tool: item.tool, error });
        }
      }
      return { attached, failed };
    },
    onSettled: (_data, _error, { appId }) => invalidate(appId),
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
