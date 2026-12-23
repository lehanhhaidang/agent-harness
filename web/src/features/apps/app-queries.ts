"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type AppResponse,
  createAppMutation,
  deleteAppMutation,
  getActiveConsoleDeploymentOptions,
  getAppOptions,
  getAppQueryKey,
  listAppDeploymentsOptions,
  listAppsOptions,
  listAppsQueryKey,
  listAppToolsQueryKey,
  listConnectionsQueryKey,
  updateAppMutation,
} from "@/shared/api";

export function useApps() {
  return useQuery(listAppsOptions());
}

export function useApp(appId: string) {
  const queryClient = useQueryClient();
  const listKey = listAppsQueryKey();
  return useQuery({
    ...getAppOptions({ path: { app_id: appId } }),
    // Seed from the `/agents` list cache (same `AppResponse` schema) to eliminate the
    // `WithApp` waterfall when navigating from `/agents` into an app; F5 direct loads
    // still fetch normally when the list cache is empty.
    initialData: () =>
      queryClient.getQueryData<AppResponse[]>(listKey)?.find((a) => a.id === appId),
    initialDataUpdatedAt: () => queryClient.getQueryState(listKey)?.dataUpdatedAt,
  });
}

export function useAppDeployments(appId: string) {
  return useQuery(listAppDeploymentsOptions({ path: { app_id: appId } }));
}

export function useActiveConsoleDeployment() {
  return useQuery(getActiveConsoleDeploymentOptions());
}

/** Every write returns the whole app: store it, and refresh the list (names, codes). */
function useStoreApp() {
  const queryClient = useQueryClient();
  return (app: AppResponse) => {
    queryClient.setQueryData(getAppQueryKey({ path: { app_id: app.id } }), app);
    return queryClient.invalidateQueries({ queryKey: listAppsQueryKey() });
  };
}

export function useCreateApp() {
  const storeApp = useStoreApp();
  return useMutation({ ...createAppMutation(), onSuccess: storeApp });
}

export function useUpdateApp() {
  const storeApp = useStoreApp();
  return useMutation({ ...updateAppMutation(), onSuccess: storeApp });
}

/** Its tools go with the agent, and its channel connections are free again. */
export function useDeleteApp() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteAppMutation(),
    onSuccess: () =>
      Promise.all(
        [listAppsQueryKey(), listAppToolsQueryKey(), listConnectionsQueryKey()].map((queryKey) =>
          queryClient.invalidateQueries({ queryKey }),
        ),
      ),
  });
}
