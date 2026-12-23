"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  getKnowledgeGraphOptions,
  getKnowledgeGraphQueryKey,
  type KnowledgeGraphResponse,
  rebuildKnowledgeGraphMutation,
  saveKnowledgeGraphMutation,
} from "@/shared/api";

const BUILD_POLL_MS = 5_000;

/** Documents the workers still have to read. A turned-off graph builds nothing. */
export function isBuilding(graph: KnowledgeGraphResponse): boolean {
  return graph.enabled && graph.building + graph.waiting > 0;
}

/** A knowledge base's graph, polled while documents wait to enter it. */
export function useKnowledgeGraph(kbId: string) {
  return useQuery({
    ...getKnowledgeGraphOptions({ path: { kb_id: kbId } }),
    refetchInterval: (query) =>
      query.state.data && isBuilding(query.state.data) ? BUILD_POLL_MS : false,
  });
}

function useStoreGraph(kbId: string) {
  const queryClient = useQueryClient();
  return (graph: KnowledgeGraphResponse) =>
    queryClient.setQueryData(getKnowledgeGraphQueryKey({ path: { kb_id: kbId } }), graph);
}

export function useSaveKnowledgeGraph(kbId: string) {
  const store = useStoreGraph(kbId);
  return useMutation({ ...saveKnowledgeGraphMutation(), onSuccess: store });
}

export function useRebuildKnowledgeGraph(kbId: string) {
  const store = useStoreGraph(kbId);
  return useMutation({ ...rebuildKnowledgeGraphMutation(), onSuccess: store });
}
