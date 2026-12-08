import { describe, expect, it } from "vitest";

import type { DeploymentResponse } from "@/shared/api";

import { deploymentsUsingRole } from "./role-list";

const base = { anonymous_role_id: null, role_mappings: [] } as unknown as DeploymentResponse;

describe("deploymentsUsingRole", () => {
  it("finds deployments that give the role anonymously or through a mapping", () => {
    const widget = { ...base, id: "w", anonymous_role_id: "r1" } as DeploymentResponse;
    const page = {
      ...base,
      id: "s",
      role_mappings: [{ external_role: "member", role_id: "r1", role_name: "staff" }],
    } as DeploymentResponse;
    const other = { ...base, id: "o", anonymous_role_id: "r2" } as DeploymentResponse;

    expect(deploymentsUsingRole("r1", [widget, page, other]).map((d) => d.id)).toEqual(["w", "s"]);
  });
});
