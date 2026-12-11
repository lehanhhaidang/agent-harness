"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addDocumentsFromFilesMutation,
  getAppKnowledgeOptions,
  getAppKnowledgeQueryKey,
  setAppKnowledgeMutation,
  testRetrievalMutation,
  deleteDocumentMutation,
  getDocumentOptions,
  listDocumentsQueryKey,
  listSegmentsOptions,
  listSegmentsQueryKey,
  reindexDocumentMutation,
  setDocumentEnabledMutation,
  setDocumentRolesMutation,
  setSegmentEnabledMutation,
  uploadDocumentMutation,
  createExternalApiMutation,
  createKnowledgeBaseMutation,
  deleteExternalApiMutation,
  deleteKnowledgeBaseMutation,
  discardKnowledgeFileMutation,
  type DocumentResponse,
  getKnowledgeBaseOptions,
  getKnowledgeBaseQueryKey,
  grantKnowledgeBaseRolesMutation,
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

/** Every write returns the whole knowledge base: store it, and refresh the list and documents. */
function useStoreKnowledgeBase() {
  const queryClient = useQueryClient();
  return (kb: KnowledgeBaseResponse) => {
    queryClient.setQueryData(getKnowledgeBaseQueryKey({ path: { kb_id: kb.id } }), kb);
    return Promise.all([
      queryClient.invalidateQueries({ queryKey: listKnowledgeBasesQueryKey() }),
      queryClient.invalidateQueries({
        queryKey: listDocumentsQueryKey({ path: { kb_id: kb.id } }),
      }),
    ]);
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

/** Adds readers without removing any, so an app page never drops another app's grants. */
export function useGrantKnowledgeBaseRoles() {
  const store = useStoreKnowledgeBase();
  return useMutation({ ...grantKnowledgeBaseRolesMutation(), onSuccess: store });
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

// ---------- documents and segments ----------

export function useDocument(kbId: string, docId: string) {
  return useQuery(getDocumentOptions({ path: { kb_id: kbId, doc_id: docId } }));
}

export function useSegments(kbId: string, docId: string, page: { offset: number; limit: number }) {
  return useQuery({
    ...listSegmentsOptions({ path: { kb_id: kbId, doc_id: docId }, query: page }),
    placeholderData: (previous) => previous,
  });
}

/** Document writes change the list (status, counts) and the base's document count. */
function useRefreshDocuments(kbId: string) {
  const queryClient = useQueryClient();
  return () =>
    Promise.all([
      queryClient.invalidateQueries({ queryKey: listDocumentsQueryKey({ path: { kb_id: kbId } }) }),
      queryClient.invalidateQueries({ queryKey: listKnowledgeBasesQueryKey() }),
      queryClient.invalidateQueries({
        queryKey: getKnowledgeBaseQueryKey({ path: { kb_id: kbId } }),
      }),
    ]);
}

/** See `useUploadKnowledgeFile` for why the request check is off. */
export function useUploadDocument(kbId: string) {
  const refresh = useRefreshDocuments(kbId);
  return useMutation({
    ...uploadDocumentMutation({ requestValidator: undefined }),
    onSuccess: refresh,
  });
}

export function useSetDocumentEnabled(kbId: string) {
  const refresh = useRefreshDocuments(kbId);
  return useMutation({ ...setDocumentEnabledMutation(), onSuccess: refresh });
}

export function useSetDocumentRoles(kbId: string) {
  const refresh = useRefreshDocuments(kbId);
  return useMutation({ ...setDocumentRolesMutation(), onSuccess: refresh });
}

export function useReindexDocument(kbId: string) {
  const refresh = useRefreshDocuments(kbId);
  return useMutation({ ...reindexDocumentMutation(), onSuccess: refresh });
}

export function useDeleteDocument(kbId: string) {
  const refresh = useRefreshDocuments(kbId);
  return useMutation({ ...deleteDocumentMutation(), onSuccess: refresh });
}

export function useSetSegmentEnabled(kbId: string, docId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    ...setSegmentEnabledMutation(),
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: listSegmentsQueryKey({ path: { kb_id: kbId, doc_id: docId } }),
      }),
  });
}

// ---------- apps and retrieval tests ----------

export function useAppKnowledge(appId: string) {
  return useQuery(getAppKnowledgeOptions({ path: { app_id: appId } }));
}

/** The response is the saved state: store it. */
export function useSetAppKnowledge() {
  const queryClient = useQueryClient();
  return useMutation({
    ...setAppKnowledgeMutation(),
    onSuccess: (saved, variables) =>
      queryClient.setQueryData(getAppKnowledgeQueryKey({ path: variables.path }), saved),
  });
}

export function useRetrievalTest() {
  return useMutation(testRetrievalMutation());
}
