"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { decideApprovalMutation, listApprovalsOptions, listApprovalsQueryKey } from "@/shared/api";

/** New requests show up by asking again, not by push (owner, 2026-12-10). */
const REFRESH_MS = 30_000;

export function useApprovals(status: "pending" | "decided") {
  return useQuery({
    ...listApprovalsOptions({ query: { status } }),
    refetchInterval: REFRESH_MS,
  });
}

export function usePendingApprovals(): number {
  return useApprovals("pending").data?.pending ?? 0;
}

/** Also refreshes after a refusal: someone else may have decided, or the request expired. */
export function useDecideApproval() {
  const queryClient = useQueryClient();
  return useMutation({
    ...decideApprovalMutation(),
    onSettled: () =>
      Promise.all(
        (["pending", "decided"] as const).map((status) =>
          queryClient.invalidateQueries({
            queryKey: listApprovalsQueryKey({ query: { status } }),
          }),
        ),
      ),
  });
}
