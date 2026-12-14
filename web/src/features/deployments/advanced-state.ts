import type { DeploymentResponse, ReadinessResponse } from "@/shared/api";

/** Readiness checks whose fix may lie in host sign-in or role mapping. */
const DEPLOYMENT_BLOCKERS = new Set(["deployment_role_unready", "widget_no_entry"]);

/** True once the admin has set up anything under Advanced, so the section opens by default. */
export function usesAdvancedSettings(deployment: DeploymentResponse): boolean {
  return (
    deployment.signing_keys.length > 0 ||
    Boolean(deployment.jwks_url) ||
    deployment.role_match_mode === "explicit"
  );
}

/** True when readiness blocks this deployment for a reason Advanced may fix. */
export function needsAttention(
  readiness: ReadinessResponse | undefined,
  deploymentId: string,
): boolean {
  return (readiness?.checks ?? []).some(
    (check) =>
      check.subject.id === deploymentId &&
      DEPLOYMENT_BLOCKERS.has(check.code) &&
      (check.status === "blocked" || check.status === "missing"),
  );
}
