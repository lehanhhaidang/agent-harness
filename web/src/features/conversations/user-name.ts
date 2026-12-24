import type { ConversationUserResponse } from "@/shared/api";

const SHOWN_ID_CHARS = 6;

/** The name the host vouched for, else the user's id; visitors have a random id, so its end is enough. */
export function userName(user: ConversationUserResponse, visitor: (id: string) => string): string {
  if (user.name) return user.name;
  return user.is_anonymous ? visitor(user.subject.slice(-SHOWN_ID_CHARS)) : user.subject;
}
