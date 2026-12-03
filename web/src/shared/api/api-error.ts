import { z } from "zod";

/** Body of an application error: `{"code": "...", "message": "..."}`. */
const applicationError = z.object({ code: z.string(), message: z.string().optional() });
/** Body of a FastAPI request validation error. */
const validationError = z.object({ detail: z.array(z.unknown()) });

/** Error code a request returns when the admin session is missing or expired. */
export const INVALID_SESSION = "invalid_session";
/** Code given to request validation errors, which carry no code of their own. */
export const VALIDATION_ERROR = "validation_error";

/**
 * The stable error code of a failed request, read from the error the generated
 * client throws (the parsed response body). `undefined` for network failures
 * and unknown bodies.
 */
export function apiErrorCode(error: unknown): string | undefined {
  const application = applicationError.safeParse(error);
  if (application.success) return application.data.code;
  if (validationError.safeParse(error).success) return VALIDATION_ERROR;
  return undefined;
}
