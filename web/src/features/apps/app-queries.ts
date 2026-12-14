"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type AppResponse,
  createAppMutation,
  getActiveConsoleDeploymentOptions,
  getActiveConsoleDeploymentQueryKey,
  getAppOptions,
  getAppQueryKey,
  listAppDeploymentsOptions,
  listAppsOptions,
  listAppsQueryKey,
  updateAppMutation,
  upsertConsoleDeploymentMutation,
} from "@/shared/api";

export function useApps() {
  return useQuery(listAppsOptions());
}

export function useApp(appId: string) {
  const queryClient = useQueryClient();
  const listKey = listAppsQueryKey();
  return useQuery({
    ...getAppOptions({ path: { app_id: appId } }),
    // Seed from the `/apps` list cache (same `AppResponse` schema) to eliminate the
    // `WithApp` waterfall when navigating from `/apps` into an app; F5 direct loads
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

export function useUpsertConsoleDeployment() {
  const queryClient = useQueryClient();
  return useMutation({
    ...upsertConsoleDeploymentMutation(),
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: [{ _id: "listAppDeployments" }] }),
        queryClient.invalidateQueries({ queryKey: getActiveConsoleDeploymentQueryKey() }),
      ]);
    },
  });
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
