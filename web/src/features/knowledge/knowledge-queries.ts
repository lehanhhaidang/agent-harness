"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  addDocumentsFromFilesMutation,
  cancelDocumentMutation,
  getAppKnowledgeOptions,
  getDefaultEmbeddingOptions,
  getDefaultEmbeddingQueryKey,
  setDefaultEmbeddingMutation,
  getAppKnowledgeQueryKey,
  setAppKnowledgeMutation,
  testRetrievalMutation,
  deleteDocumentMutation,
  getDocumentOptions,
  getUploadLimitsOptions,
  listDocumentsQueryKey,
  listSegmentsOptions,
  listSegmentsQueryKey,
  reindexDocumentMutation,
  setDocumentEnabledMutation,
  setDocumentPropertiesMutation,
  setPropertyFieldsMutation,
  setSegmentEnabledMutation,
  uploadDocumentMutation,
  createExternalApiMutation,
  createKnowledgeBaseMutation,
  deleteExternalApiMutation,
  deleteKnowledgeBaseMutation,
  type EmbeddingBody,
  discardKnowledgeFileMutation,
  getKnowledgeBaseOptions,
  getKnowledgeBaseQueryKey,
  type KnowledgeBaseResponse,
  listDocumentsOptions,
  listEmbeddingProvidersOptions,
  listExternalApisOptions,
  listExternalApisQueryKey,
  listKnowledgeBasesOptions,
  listKnowledgeBasesQueryKey,
  listReaderStatusesOptions,
  listRerankProvidersOptions,
  previewKnowledgeFileChunksMutation,
  updateExternalApiMutation,
  updateKnowledgeBaseMutation,
  uploadKnowledgeFileMutation,
} from "@/shared/api";

import {
  FINISHED_DOCUMENT_STATUSES,
  INDEXING_POLL_MS,
  READER_STATUS_STALE_MS,
} from "./knowledge-constants";

const FINISHED = FINISHED_DOCUMENT_STATUSES;

export function useUploadLimits() {
  return useQuery(getUploadLimitsOptions());
}

export function useKnowledgeBases() {
  return useQuery(listKnowledgeBasesOptions());
}

export function useKnowledgeBase(kbId: string) {
  return useQuery(getKnowledgeBaseOptions({ path: { kb_id: kbId } }));
}

export function useReaderStatuses() {
  return useQuery({
    ...listReaderStatusesOptions(),
    staleTime: READER_STATUS_STALE_MS,
  });
}

export function useEmbeddingProviders() {
  return useQuery(listEmbeddingProvidersOptions());
}

/**
 * What a new knowledge base starts with: the workspace's default embedding model, or keywords only.
 * `ready` is false until that is known.
 */
export function useNewBaseEmbedding(): { ready: boolean; embedding: Required<EmbeddingBody> } {
  const query = useDefaultEmbedding();
  return {
    ready: !query.isPending,
    embedding: query.data?.embedding ?? { provider: null, model: null },
  };
}

export function useDefaultEmbedding() {
  return useQuery(getDefaultEmbeddingOptions());
}

/** A failed test call is a normal answer (`ok: false`) that keeps the earlier default. */
export function useSetDefaultEmbedding() {
  const queryClient = useQueryClient();
  return useMutation({
    ...setDefaultEmbeddingMutation(),
    onSuccess: (result) => queryClient.setQueryData(getDefaultEmbeddingQueryKey(), result.default),
  });
}

export function useRerankProviders() {
  return useQuery(listRerankProvidersOptions());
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

export function useSetPropertyFields() {
  const store = useStoreKnowledgeBase();
  return useMutation({ ...setPropertyFieldsMutation(), onSuccess: store });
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

export function useSetDocumentProperties(kbId: string) {
  const refresh = useRefreshDocuments(kbId);
  return useMutation({ ...setDocumentPropertiesMutation(), onSuccess: refresh });
}

export function useReindexDocument(kbId: string) {
  const refresh = useRefreshDocuments(kbId);
  return useMutation({ ...reindexDocumentMutation(), onSuccess: refresh });
}

export function useCancelDocument(kbId: string) {
  const refresh = useRefreshDocuments(kbId);
  return useMutation({ ...cancelDocumentMutation(), onSuccess: refresh });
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
