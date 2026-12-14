// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PolicyLimitsResponse, RoleResponse, ToolPolicyFields } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { PolicyForm, type PolicyTool } from "./policy-form";

const LIMITS: PolicyLimitsResponse = {
  admin_approval_timeout_seconds: 1800,
  app_tool_timeout_seconds: 60,
  calls_per_minute: 30,
  end_user_approval_timeout_seconds: 300,
  max_approval_timeout_seconds: 86400,
  max_tool_calls: 10,
  max_tools: 50,
  tool_timeout_seconds: 30,
  warn_above_tools: 20,
};
const ROLE = {
  id: "r1",
  app_id: "a1",
  name: "support",
  published_version: 1,
} as unknown as RoleResponse;

function tool(extra: Partial<PolicyTool> = {}): PolicyTool {
  return {
    tool: "crm__create_ticket",
    source: "mcp",
    parameters: { type: "object", properties: { amount: { type: "number" } } },
    settings_schema: [],
    modes: { r1: { mode: "allow" } },
    ...extra,
  } as PolicyTool;
}

function show(policyTool: PolicyTool, onSubmit: (policy: ToolPolicyFields) => void) {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <PolicyForm
        tool={policyTool}
        roles={[ROLE]}
        anonymousRole={null}
        limits={LIMITS}
        submitLabel="Save"
        pending={false}
        error={null}
        onSubmit={onSubmit}
        onCancel={() => {}}
      />
    </I18nextProvider>,
  );
}

afterEach(cleanup);

describe("PolicyForm", () => {
  it("keeps Advanced closed for a plain tool and still submits its limits", () => {
    const onSubmit = vi.fn<(policy: ToolPolicyFields) => void>();
    show(tool({ timeout_seconds: null }), onSubmit);
    const advanced = screen.getByRole("button", { name: /Advanced/ });
    expect(advanced.getAttribute("aria-expanded")).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ modes: { r1: { mode: "allow" } }, timeout_seconds: null }),
    );
  });

  it("opens Advanced when the tool already has a condition and keeps it on save", () => {
    const onSubmit = vi.fn<(policy: ToolPolicyFields) => void>();
    const condition = {
      match: "any" as const,
      rules: [{ argument: "amount", operator: ">" as const, value: 100 }],
    };
    show(tool({ modes: { r1: { mode: "approval", condition } }, timeout_seconds: 20 }), onSubmit);
    expect(screen.getByRole("button", { name: /Advanced/ }).getAttribute("aria-expanded")).toBe(
      "true",
    );

    fireEvent.click(screen.getByRole("button", { name: /Advanced/ }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        modes: { r1: { mode: "approval", condition } },
        timeout_seconds: 20,
      }),
    );
  });

  it("opens Advanced when a folded limit input fails constraint validation", () => {
    const onSubmit = vi.fn<(policy: ToolPolicyFields) => void>();
    show(tool({ timeout_seconds: null }), onSubmit);
    const advanced = screen.getByRole("button", { name: /Advanced/ });
    expect(advanced.getAttribute("aria-expanded")).toBe("false");

    const timeout = document.querySelector<HTMLInputElement>('input[name="timeout_seconds"]');
    expect(timeout).toBeTruthy();
    fireEvent.invalid(timeout!);
    expect(advanced.getAttribute("aria-expanded")).toBe("true");
  });
});
