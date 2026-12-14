"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type ConversationMessagesResponse,
  deleteWidgetConversation,
  getWidgetConversationMessages,
  HTTP_UNAUTHORIZED,
  listWidgetConversations,
  widgetClient,
} from "@/shared/api";

import type { ChatAuth } from "./use-chat-stream";

export function conversationListKey(scopeKey: string) {
  return ["widget", "conversations", scopeKey] as const;
}

async function withTokenRetry<T>(
  auth: ChatAuth,
  call: (token: string | undefined) => Promise<{ data?: T; response?: Response; error?: unknown }>,
): Promise<T> {
  let res = await call(auth.token());
  if (res.response?.status === HTTP_UNAUTHORIZED) {
    const renewed = await auth.renew();
    res = await call(renewed);
  }
  if (!res.data) {
    throw res.error ?? new Error("Request failed");
  }
  return res.data;
}

export function useWidgetConversations(auth: ChatAuth, scopeKey: string, enabled: boolean) {
  return useQuery({
    queryKey: conversationListKey(scopeKey),
    queryFn: () =>
      withTokenRetry(auth, (token) =>
        listWidgetConversations({ client: widgetClient, auth: token }),
      ),
    enabled: enabled && Boolean(auth.token()),
  });
}

export function useDeleteWidgetConversation(auth: ChatAuth, scopeKey: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (conversationId: string) => {
      let res = await deleteWidgetConversation({
        client: widgetClient,
        auth: auth.token(),
        path: { conversation_id: conversationId },
      });
      if (res.response?.status === HTTP_UNAUTHORIZED) {
        const renewed = await auth.renew();
        res = await deleteWidgetConversation({
          client: widgetClient,
          auth: renewed,
          path: { conversation_id: conversationId },
        });
      }
      if (!res.response?.ok) {
        throw res.error ?? new Error("Delete failed");
      }
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: conversationListKey(scopeKey) }),
  });
}

export function fetchConversationMessages(
  auth: ChatAuth,
  conversationId: string,
): Promise<ConversationMessagesResponse> {
  return withTokenRetry(auth, (token) =>
    getWidgetConversationMessages({
      client: widgetClient,
      auth: token,
      path: { conversation_id: conversationId },
    }),
  );
}
