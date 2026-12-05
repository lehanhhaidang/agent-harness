"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addRoleMutation,
  deleteRoleMutation,
  getAppOptions,
  getPromptOptions,
  getPromptQueryKey,
  listRolesOptions,
  listRolesQueryKey,
  type PromptStateResponse,
  publishPromptMutation,
  rollbackPromptMutation,
  savePromptDraftMutation,
  setRoleModelMutation,
} from "@/shared/api";

export function useRoleApp(appId: string) {
  return useQuery(getAppOptions({ path: { app_id: appId } }));
}

export function useRoles(appId: string) {
  return useQuery(listRolesOptions({ path: { app_id: appId } }));
}

export function usePrompt(roleId: string) {
  return useQuery(getPromptOptions({ path: { role_id: roleId } }));
}

function useInvalidateRoles(appId: string) {
  const queryClient = useQueryClient();
  return () =>
    queryClient.invalidateQueries({ queryKey: listRolesQueryKey({ path: { app_id: appId } }) });
}

export function useAddRole(appId: string) {
  const invalidateRoles = useInvalidateRoles(appId);
  return useMutation({ ...addRoleMutation(), onSuccess: invalidateRoles });
}

export function useDeleteRole(appId: string) {
  const invalidateRoles = useInvalidateRoles(appId);
  return useMutation({ ...deleteRoleMutation(), onSuccess: invalidateRoles });
}

/**
 * Prompt writes return the whole prompt state: store it. The role list shows
 * each role's model and published version, so it is refreshed too.
 */
function useStorePrompt(appId: string) {
  const queryClient = useQueryClient();
  const invalidateRoles = useInvalidateRoles(appId);
  return (state: PromptStateResponse) => {
    queryClient.setQueryData(getPromptQueryKey({ path: { role_id: state.role.id } }), state);
    return invalidateRoles();
  };
}

export function useSetRoleModel(appId: string) {
  const queryClient = useQueryClient();
  const invalidateRoles = useInvalidateRoles(appId);
  return useMutation({
    ...setRoleModelMutation(),
    onSuccess: (role) =>
      Promise.all([
        invalidateRoles(),
        queryClient.invalidateQueries({
          queryKey: getPromptQueryKey({ path: { role_id: role.id } }),
        }),
      ]),
  });
}

export function useSavePromptDraft(appId: string) {
  return useMutation({ ...savePromptDraftMutation(), onSuccess: useStorePrompt(appId) });
}

export function usePublishPrompt(appId: string) {
  return useMutation({ ...publishPromptMutation(), onSuccess: useStorePrompt(appId) });
}

export function useRollbackPrompt(appId: string) {
  return useMutation({ ...rollbackPromptMutation(), onSuccess: useStorePrompt(appId) });
}
