"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  createConnectionMutation,
  deleteConnectionMutation,
  listChannelsOptions,
  listConnectionsOptions,
  listConnectionsQueryKey,
  recheckConnectionMutation,
  updateConnectionMutation,
} from "@/shared/api";

export function useChannels() {
  return useQuery(listChannelsOptions());
}

export function useConnections() {
  return useQuery(listConnectionsOptions());
}

function useRefreshConnections() {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: listConnectionsQueryKey() });
}

export function useCreateConnection() {
  const refresh = useRefreshConnections();
  return useMutation({ ...createConnectionMutation(), onSuccess: refresh });
}

export function useUpdateConnection() {
  const refresh = useRefreshConnections();
  return useMutation({ ...updateConnectionMutation(), onSuccess: refresh });
}

export function useRecheckConnection() {
  const refresh = useRefreshConnections();
  return useMutation({ ...recheckConnectionMutation(), onSuccess: refresh });
}

export function useDeleteConnection() {
  const refresh = useRefreshConnections();
  return useMutation({ ...deleteConnectionMutation(), onSuccess: refresh });
}
