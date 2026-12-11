import { describe, expect, it } from "vitest";

import type { DeploymentResponse, ReadinessResponse } from "@/shared/api";

import { needsAttention, usesAdvancedSettings } from "./advanced-state";

const base = {
  id: "d1",
  signing_keys: [],
  jwks_url: null,
  role_match_mode: "direct",
} as unknown as DeploymentResponse;

function check(code: string, status: "done" | "blocked", id = "d1") {
  return { code, status, fix: "", subject: { id, kind: "deployment", name: "Widget" } } as const;
}

describe("usesAdvancedSettings", () => {
  it("is false for a fresh deployment", () => {
    expect(usesAdvancedSettings(base)).toBe(false);
  });

  it("is true once host sign-in or explicit mapping is set up", () => {
    expect(usesAdvancedSettings({ ...base, jwks_url: "https://host/jwks" })).toBe(true);
    expect(usesAdvancedSettings({ ...base, role_match_mode: "explicit" })).toBe(true);
    expect(
      usesAdvancedSettings({
        ...base,
        signing_keys: [{ id: "k", kid: "k", label: "k", created_at: "" }],
      } as unknown as DeploymentResponse),
    ).toBe(true);
  });
});

describe("needsAttention", () => {
  it("flags a blocked deployment check for this deployment only", () => {
    const readiness: ReadinessResponse = {
      ready: false,
      checks: [
        check("widget_no_entry", "blocked"),
        check("deployment_role_unready", "blocked", "d2"),
      ],
    };
    expect(needsAttention(readiness, "d1")).toBe(true);
    expect(needsAttention(readiness, "d3")).toBe(false);
  });

  it("ignores passed checks and missing readiness", () => {
    expect(needsAttention({ ready: true, checks: [check("widget_no_entry", "done")] }, "d1")).toBe(
      false,
    );
    expect(needsAttention(undefined, "d1")).toBe(false);
  });
});
