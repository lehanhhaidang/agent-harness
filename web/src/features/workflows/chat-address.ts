import type { ChatResponse } from "@/shared/api";

/** What the Send node stores for a chat the bot has seen, in the form its platform can send to. */
export function chatAddress(
  channel: string | undefined,
  chat: Pick<ChatResponse, "id" | "kind" | "username">,
): string {
  if (chat.kind === "channel" && chat.username) return `@${chat.username}`;
  // A private chat is recorded by its user, and Discord reads a bare id as a channel.
  if (channel === "discord" && chat.kind === "private") return `user:${chat.id}`;
  return chat.id;
}
