import { describe, expect, it } from "vitest";

import { listAppDeploymentsQueryKey, tokenRenewalDelayMs } from "@/shared/api";
import { operationKeyPrefix } from "@/shared/query";
import { ROUTE_PATTERNS, ROUTES } from "@/shared/routes";

describe("shared routes and query helpers", () => {
  it("builds consistent agent, knowledge, workflow, and standalone routes", () => {
    expect(ROUTES.agentDeployment("a1", "d2")).toBe("/agents/a1/deployments/d2");
    expect(ROUTES.workflowRuns("w1", "r9")).toBe("/workflows/w1/runs?run=r9");
    expect(ROUTES.standaloneChat("abc")).toBe("/s/abc");
    expect(ROUTE_PATTERNS.agentDeploymentId.exec(ROUTES.agentDeployment("a1", "d2"))?.[1]).toBe(
      "d2",
    );
  });

  it("extracts operation-only query key prefixes from generated keys", () => {
    expect(operationKeyPrefix(listAppDeploymentsQueryKey({ path: { app_id: "any" } }))).toEqual([
      { _id: "listAppDeployments" },
    ]);
  });

  it("computes token renewal delay with a 30s floor", () => {
    expect(tokenRenewalDelayMs(undefined)).toBe(false);
    expect(tokenRenewalDelayMs(3600)).toBe(3540 * 1000);
    expect(tokenRenewalDelayMs(45)).toBe(30 * 1000);
  });
});
