"use client";

import {
  keepPreviousData,
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useEffect } from "react";

import {
  acceptQuestionSetMutation,
  addQuestionMutation,
  cancelEvaluationMutation,
  createEmptyQuestionSetMutation,
  deleteEvaluationMutation,
  deleteQuestionSetMutation,
  type EvaluationStatus,
  generateQuestionSetMutation,
  getAppKnowledgeOptions,
  getEvaluationOptions,
  getEvaluationQueryKey,
  getPromptOptions,
  getQuestionSetOptions,
  getQuestionSetQueryKey,
  listDocumentsOptions,
  listEmbeddingProvidersOptions,
  listEvaluationMetricsOptions,
  listEvaluationRowsOptions,
  listEvaluationRowsQueryKey,
  listEvaluationsOptions,
  listEvaluationsQueryKey,
  listKnowledgeBasesOptions,
  listQuestionSetsOptions,
  listQuestionSetsQueryKey,
  removeQuestionMutation,
  renameQuestionSetMutation,
  replaceQuestionMutation,
  resumeEvaluationMutation,
  startEvaluationMutation,
  stopGeneratingQuestionsMutation,
  uploadQuestionSetMutation,
} from "@/shared/api";
import { operationKeyPrefix } from "@/shared/query";

const POLL_MS = 4_000;
export const ROWS_PER_PAGE = 20;

export function isActive(status: EvaluationStatus): boolean {
  return status === "pending" || status === "running";
}

export function useMetrics() {
  return useQuery({ ...listEvaluationMetricsOptions(), staleTime: Infinity });
}

export function useEmbeddingProviders() {
  return useQuery(listEmbeddingProvidersOptions());
}

/** The chosen agent's prompts, to start a variant from. */
export function useAgentPrompt(appId: string | null) {
  return useQuery({
    ...getPromptOptions({ path: { app_id: appId ?? "" } }),
    enabled: appId !== null,
  });
}

export function useQuestionSets(enabled = true) {
  return useQuery({
    ...listQuestionSetsOptions(),
    enabled,
    refetchInterval: (query) =>
      query.state.data?.some((set) => set.status === "generating") ? POLL_MS : false,
  });
}

export function useQuestionSet(setId: string) {
  return useQuery({
    ...getQuestionSetOptions({ path: { set_id: setId } }),
    refetchInterval: (query) => (query.state.data?.status === "generating" ? POLL_MS : false),
  });
}

/** The agent's knowledge bases that have their own documents; external ones keep no passages here. */
export function useAgentKnowledge(appId: string | null) {
  const linked = useQuery({
    ...getAppKnowledgeOptions({ path: { app_id: appId ?? "" } }),
    enabled: appId !== null,
  });
  const bases = useQuery({ ...listKnowledgeBasesOptions(), enabled: appId !== null });
  const ids = linked.data?.knowledge_base_ids;
  return {
    data: ids && bases.data?.filter((base) => ids.includes(base.id) && !base.external),
    error: linked.error ?? bases.error,
  };
}

/** Documents that can be asked about, of every given knowledge base. */
export function useReadyDocuments(baseIds: readonly string[]) {
  const lists = useQueries({
    queries: baseIds.map((kbId) => listDocumentsOptions({ path: { kb_id: kbId } })),
  });
  return {
    pending: lists.some((list) => list.isPending),
    items: lists
      .flatMap((list) => list.data ?? [])
      .filter((item) => item.enabled && item.status === "ready"),
  };
}

/** Every change of a set shows in the list and on its own page. */
function useRefreshQuestionSets() {
  const queryClient = useQueryClient();
  return async () => {
    const anySet = getQuestionSetQueryKey({ path: { set_id: "" } });
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: listQuestionSetsQueryKey() }),
      queryClient.invalidateQueries({ queryKey: operationKeyPrefix(anySet) }),
    ]);
  };
}

export function useCreateQuestionSet() {
  return useMutation({ ...createEmptyQuestionSetMutation(), onSuccess: useRefreshQuestionSets() });
}

export function useGenerateQuestions() {
  return useMutation({ ...generateQuestionSetMutation(), onSuccess: useRefreshQuestionSets() });
}

export function useStopGenerating() {
  return useMutation({ ...stopGeneratingQuestionsMutation(), onSuccess: useRefreshQuestionSets() });
}

export function useAcceptQuestionSet() {
  return useMutation({ ...acceptQuestionSetMutation(), onSuccess: useRefreshQuestionSets() });
}

export function useRenameQuestionSet() {
  return useMutation({ ...renameQuestionSetMutation(), onSuccess: useRefreshQuestionSets() });
}

export function useAddQuestion() {
  return useMutation({ ...addQuestionMutation(), onSuccess: useRefreshQuestionSets() });
}

export function useReplaceQuestion() {
  return useMutation({ ...replaceQuestionMutation(), onSuccess: useRefreshQuestionSets() });
}

export function useRemoveQuestion() {
  return useMutation({ ...removeQuestionMutation(), onSuccess: useRefreshQuestionSets() });
}

/** The API checks the file; the request check is off because the generated one takes a file for text and refuses it. */
export function useUploadQuestionSet() {
  return useMutation({
    ...uploadQuestionSetMutation({ requestValidator: undefined }),
    onSuccess: useRefreshQuestionSets(),
  });
}

/** Refreshes the list only: the page of the deleted set may still be open. */
export function useDeleteQuestionSet() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteQuestionSetMutation(),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listQuestionSetsQueryKey() }),
  });
}

/** The newest evaluations, polled while one is running. */
export function useEvaluations() {
  return useQuery({
    ...listEvaluationsOptions(),
    refetchInterval: (query) =>
      query.state.data?.some((item) => isActive(item.status)) ? POLL_MS : false,
  });
}

export function useEvaluation(evaluationId: string) {
  return useQuery({
    ...getEvaluationOptions({ path: { evaluation_id: evaluationId } }),
    refetchInterval: (query) =>
      query.state.data && isActive(query.state.data.status) ? POLL_MS : false,
  });
}

/** One page of questions with their answers, polled while answers are still coming. */
export function useEvaluationRows(
  evaluationId: string,
  { page, failedCriteria, active }: { page: number; failedCriteria: boolean; active: boolean },
) {
  const rows = useQuery({
    ...listEvaluationRowsOptions({
      path: { evaluation_id: evaluationId },
      query: {
        offset: page * ROWS_PER_PAGE,
        limit: ROWS_PER_PAGE,
        failed_criteria: failedCriteria,
      },
    }),
    placeholderData: keepPreviousData,
    refetchInterval: active ? POLL_MS : false,
  });
  const { refetch } = rows;
  // Polling stops with the evaluation, so the last answers are read once more when it ends.
  useEffect(() => {
    if (!active) void refetch();
  }, [active, refetch]);
  return rows;
}

/** Every change of an evaluation shows in the list and on its own page. */
function useRefreshEvaluations() {
  const queryClient = useQueryClient();
  return async () => {
    const anyEvaluation = { path: { evaluation_id: "" } };
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: listEvaluationsQueryKey() }),
      queryClient.invalidateQueries({
        queryKey: operationKeyPrefix(getEvaluationQueryKey(anyEvaluation)),
      }),
      queryClient.invalidateQueries({
        queryKey: operationKeyPrefix(listEvaluationRowsQueryKey(anyEvaluation)),
      }),
    ]);
  };
}

export function useStartEvaluation() {
  return useMutation({ ...startEvaluationMutation(), onSuccess: useRefreshEvaluations() });
}

export function useCancelEvaluation() {
  return useMutation({ ...cancelEvaluationMutation(), onSuccess: useRefreshEvaluations() });
}

export function useResumeEvaluation() {
  return useMutation({ ...resumeEvaluationMutation(), onSuccess: useRefreshEvaluations() });
}

export function useDeleteEvaluation() {
  const queryClient = useQueryClient();
  return useMutation({
    ...deleteEvaluationMutation(),
    // The page of the deleted evaluation is still open here, so its own query is left alone.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: listEvaluationsQueryKey() }),
  });
}
