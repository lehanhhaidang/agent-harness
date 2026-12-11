// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { RoleResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { KnowledgeReaders } from "./knowledge-readers";

const mutate = vi.fn<(variables: unknown) => void>();
vi.mock("./knowledge-queries", () => ({
  useGrantKnowledgeBaseRoles: () => ({ mutate, isPending: false, isError: false, error: null }),
}));
vi.mock("next/link", () => ({
  default: ({ href, children }: { href: string; children: React.ReactNode }) => (
    <a href={href}>{children}</a>
  ),
}));

const role = (id: string, name: string) => ({ id, name, app_id: "a1" }) as unknown as RoleResponse;

function show(roleIds: string[], appRoles: RoleResponse[]) {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <KnowledgeReaders kbId="kb1" roleIds={roleIds} appRoles={appRoles} />
    </I18nextProvider>,
  );
}

afterEach(() => {
  cleanup();
  mutate.mockReset();
});

describe("KnowledgeReaders", () => {
  it("names the app roles that can read the base", () => {
    show(["r1", "other-app-role"], [role("r1", "support"), role("r2", "sales")]);
    expect(screen.getByText(/support/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Grant read access" })).toBeNull();
  });

  it("pre-ticks the only role and grants it without touching other grants", () => {
    show(["other-app-role"], [role("r1", "support")]);
    expect(screen.getByRole("checkbox", { name: "support" }).getAttribute("aria-checked")).toBe(
      "true",
    );
    fireEvent.click(screen.getByRole("button", { name: "Grant read access" }));
    expect(mutate).toHaveBeenCalledWith({ path: { kb_id: "kb1" }, body: { role_ids: ["r1"] } });
  });

  it("asks which role when the app has several", () => {
    show([], [role("r1", "support"), role("r2", "sales")]);
    const button = screen.getByRole("button", { name: "Grant read access" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: "sales" }));
    fireEvent.click(button);
    expect(mutate).toHaveBeenCalledWith({ path: { kb_id: "kb1" }, body: { role_ids: ["r2"] } });
  });
});
