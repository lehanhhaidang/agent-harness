import type { ChatErrorCode } from "./generated/types.gen";

/** Stable error codes matched explicitly in UI flows beyond generic `useApiErrorText`. */
export const ERROR_CODES = {
  tooManyActiveRuns: "too_many_active_runs",
  rateLimited: "rate_limited" satisfies ChatErrorCode,
  notConfigured: "not_configured" satisfies ChatErrorCode,
  internalError: "internal_error" satisfies ChatErrorCode,
  workflowFailed: "workflow_failed" satisfies ChatErrorCode,
  interrupted: "interrupted",
  approvalRejected: "approval_rejected",
  approvalExpired: "approval_expired",
  signInRequired: "sign_in_required",
  appInUse: "app_in_use",
  invalidWorkflow: "invalid_workflow",
} as const;
