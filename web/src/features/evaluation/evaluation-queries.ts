"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import {
  cancelEvaluationMutation,
  deleteEvaluationMutation,
  deleteQuestionSetMutation,
  type EvaluationStatus,
  getEvaluationOptions,
  getEvaluationQueryKey,
  getPromptOptions,
  getQuestionSetOptions,
  listEmbeddingProvidersOptions,
  listEvaluationMetricsOptions,
  listEvaluationRowsOptions,
  listEvaluationRowsQueryKey,
  listEvaluationsOptions,
  listEvaluationsQueryKey,
  listQuestionSetsOptions,
  listQuestionSetsQueryKey,
  resumeEvaluationMutation,
  startEvaluationMutation,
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

export function useQuestionSets() {
  return useQuery(listQuestionSetsOptions());
}

export function useQuestionSet(setId: string) {
  return useQuery(getQuestionSetOptions({ path: { set_id: setId } }));
}

function useRefreshQuestionSets() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: listQuestionSetsQueryKey() });
}

/** The API checks the file; the request check is off because the generated one takes a file for text and refuses it. */
export function useUploadQuestionSet() {
  return useMutation({
    ...uploadQuestionSetMutation({ requestValidator: undefined }),
    onSuccess: useRefreshQuestionSets(),
  });
}

export function useDeleteQuestionSet() {
  return useMutation({ ...deleteQuestionSetMutation(), onSuccess: useRefreshQuestionSets() });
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
export function useEvaluationRows(evaluationId: string, page: number, active: boolean) {
  const rows = useQuery({
    ...listEvaluationRowsOptions({
      path: { evaluation_id: evaluationId },
      query: { offset: page * ROWS_PER_PAGE, limit: ROWS_PER_PAGE },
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
