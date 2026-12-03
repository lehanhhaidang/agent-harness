"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type AppResponse,
  createAppMutation,
  getAppOptions,
  getAppQueryKey,
  listAppsOptions,
  listAppsQueryKey,
  rotateSiteKeyMutation,
  updateAppMutation,
} from "@/shared/api";

export function useApps() {
  return useQuery(listAppsOptions());
}

export function useApp(appId: string) {
  return useQuery(getAppOptions({ path: { app_id: appId } }));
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

export function useRotateSiteKey() {
  const storeApp = useStoreApp();
  return useMutation({ ...rotateSiteKeyMutation(), onSuccess: storeApp });
}
