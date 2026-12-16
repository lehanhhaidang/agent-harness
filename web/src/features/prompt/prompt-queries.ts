"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  getPromptOptions,
  getPromptQueryKey,
  type PromptStateResponse,
  publishPromptMutation,
  rollbackPromptMutation,
  savePromptDraftMutation,
} from "@/shared/api";

export function usePrompt(appId: string) {
  return useQuery(getPromptOptions({ path: { app_id: appId } }));
}

/** Prompt writes return the whole prompt state: store it. */
function useStorePrompt() {
  const queryClient = useQueryClient();
  return (state: PromptStateResponse) =>
    queryClient.setQueryData(getPromptQueryKey({ path: { app_id: state.app_id } }), state);
}

export function useSavePromptDraft() {
  return useMutation({ ...savePromptDraftMutation(), onSuccess: useStorePrompt() });
}

export function usePublishPrompt() {
  return useMutation({ ...publishPromptMutation(), onSuccess: useStorePrompt() });
}

export function useRollbackPrompt() {
  return useMutation({ ...rollbackPromptMutation(), onSuccess: useStorePrompt() });
}
