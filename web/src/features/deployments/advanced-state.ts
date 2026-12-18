import type { DeploymentResponse, ReadinessCheckCode, ReadinessResponse } from "@/shared/api";

/** Readiness checks whose fix may lie in host sign-in. */
const DEPLOYMENT_BLOCKERS: ReadonlySet<ReadinessCheckCode> = new Set(["widget_no_entry"]);

/** True once the admin has set up anything under Advanced, so the section opens by default. */
export function usesAdvancedSettings(deployment: DeploymentResponse): boolean {
  return deployment.signing_keys.length > 0 || Boolean(deployment.jwks_url);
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
