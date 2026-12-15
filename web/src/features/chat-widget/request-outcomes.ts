import { HTTP_FORBIDDEN, type InputAction } from "@/shared/api";

import type { RequestOutcome } from "./chat-reducer";
import type { AnswerResult } from "./question-card";

const HTTP_UNPROCESSABLE = 422;
export const OUTCOME_OF_ACTION: Record<InputAction, RequestOutcome> = {
  accept: "answered",
  decline: "declined",
  cancel: "dismissed",
};

/** How a request ended that someone or something else decided first (`409 already_decided`). */
export function outcomeOf(error: unknown): RequestOutcome {
  const body = (error ?? {}) as { status?: unknown; expired?: unknown };
  if (body.expired === true) return "expired";
  if (body.status === "approved") return "confirmed";
  if (body.status === "answered" || body.status === "declined") return body.status;
  if (body.status === "cancelled") return "dismissed";
  return body.status === "rejected" ? "cancelled" : "decided";
}

/** What a refused answer says: the field and the rule it broke, or who may answer. */
export function answerProblem(status: number | undefined, error: unknown): AnswerResult {
  if (status === HTTP_FORBIDDEN) return "not_approver";
  const body = (error ?? {}) as { field?: unknown; rule?: unknown };
  if (status === HTTP_UNPROCESSABLE && typeof body.rule === "string") {
    return { field: typeof body.field === "string" ? body.field : null, rule: body.rule };
  }
  return "failed";
}
