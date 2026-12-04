"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addDocumentsFromFilesMutation,
  createExternalApiMutation,
  createKnowledgeBaseMutation,
  deleteExternalApiMutation,
  deleteKnowledgeBaseMutation,
  discardKnowledgeFileMutation,
  type DocumentResponse,
  getKnowledgeBaseOptions,
  getKnowledgeBaseQueryKey,
  type KnowledgeBaseResponse,
  listDocumentsOptions,
  listEmbeddingProvidersOptions,
  listExternalApisOptions,
  listExternalApisQueryKey,
  listKnowledgeBasesOptions,
  listKnowledgeBasesQueryKey,
  listKnowledgeRoleOptionsOptions,
  listReaderStatusesOptions,
  previewKnowledgeFileChunksMutation,
  setKnowledgeBaseRolesMutation,
  updateExternalApiMutation,
  updateKnowledgeBaseMutation,
  uploadKnowledgeFileMutation,
} from "@/shared/api";

/** Documents still being indexed are polled at this interval. */
const INDEXING_POLL_MS = 2000;
const FINISHED: ReadonlySet<DocumentResponse["status"]> = new Set(["ready", "error"]);

export function useKnowledgeBases() {
  return useQuery(listKnowledgeBasesOptions());
}

export function useKnowledgeBase(kbId: string) {
  return useQuery(getKnowledgeBaseOptions({ path: { kb_id: kbId } }));
}

export function useReaderStatuses() {
  return useQuery(listReaderStatusesOptions());
}

export function useEmbeddingProviders() {
  return useQuery(listEmbeddingProvidersOptions());
}

export function useRoleOptions() {
  return useQuery(listKnowledgeRoleOptionsOptions());
}

export function useExternalApis() {
  return useQuery(listExternalApisOptions());
}

/** The documents of a base, polled while any of them is still being indexed. */
export function useIndexingDocuments(kbId: string) {
  return useQuery({
    ...listDocumentsOptions({ path: { kb_id: kbId } }),
    refetchInterval: (query) =>
      query.state.data?.every((doc) => FINISHED.has(doc.status)) ? false : INDEXING_POLL_MS,
  });
}

/** Every write returns the whole knowledge base: store it, and refresh the list. */
function useStoreKnowledgeBase() {
  const queryClient = useQueryClient();
  return (kb: KnowledgeBaseResponse) => {
    queryClient.setQueryData(getKnowledgeBaseQueryKey({ path: { kb_id: kb.id } }), kb);
    return queryClient.invalidateQueries({ queryKey: listKnowledgeBasesQueryKey() });
  };
}

export function useCreateKnowledgeBase() {
  const store = useStoreKnowledgeBase();
  return useMutation({ ...createKnowledgeBaseMutation(), onSuccess: store });
}

export function useUpdateKnowledgeBase() {
  const store = useStoreKnowledgeBase();
  return useMutation({ ...updateKnowledgeBaseMutation(), onSuccess: store });
}

export function useSetKnowledgeBaseRoles() {
  const store = useStoreKnowledgeBase();
  return useMutation({ ...setKnowledgeBaseRolesMutation(), onSuccess: store });
}

export function useDeleteKnowledgeBase() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteKnowledgeBaseMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listKnowledgeBasesQueryKey() }),
  });
}

/**
 * The generator's zod plugin types binary form fields as strings, so the SDK's request check would
 * reject every `File`; the TypeScript types are right and the backend validates the upload anyway.
 */
export function useUploadKnowledgeFile() {
  return useMutation(uploadKnowledgeFileMutation({ requestValidator: undefined }));
}

export function useDiscardKnowledgeFile() {
  return useMutation(discardKnowledgeFileMutation());
}

export function usePreviewChunks() {
  return useMutation(previewKnowledgeFileChunksMutation());
}

export function useAddDocumentsFromFiles() {
  const queryClient = useQueryClient();
  return useMutation({
    ...addDocumentsFromFilesMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listKnowledgeBasesQueryKey() }),
  });
}

function useRefreshExternalApis() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: listExternalApisQueryKey() });
}

export function useCreateExternalApi() {
  const refresh = useRefreshExternalApis();
  return useMutation({ ...createExternalApiMutation(), onSuccess: refresh });
}

export function useUpdateExternalApi() {
  const refresh = useRefreshExternalApis();
  return useMutation({ ...updateExternalApiMutation(), onSuccess: refresh });
}

export function useDeleteExternalApi() {
  const refresh = useRefreshExternalApis();
  return useMutation({ ...deleteExternalApiMutation(), onSuccess: refresh });
}
