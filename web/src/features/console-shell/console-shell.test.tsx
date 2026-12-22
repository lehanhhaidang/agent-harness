// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";
import { SIDEBAR_STORAGE_KEY } from "@/shared/storage";

import { ConsoleShell } from "./console-shell";

const route = vi.hoisted(() => ({ path: "/agents" }));
vi.mock("next/navigation", () => ({ usePathname: () => route.path }));
vi.mock("@/features/session", () => ({
  SessionGuard: ({ children }: { children: ReactNode }) => children,
  SignOutButton: () => null,
}));
vi.mock("@/features/setup-agent", () => ({ SetupAgentLauncher: () => null }));
vi.mock("@/features/approvals", () => ({ usePendingApprovals: () => 0 }));
vi.mock("@/features/tools", () => ({ useToolsToReview: () => 0 }));
vi.mock("@/shared/theme", () => ({
  useIsHydrated: () => true,
  useThemePreference: () => ({ resolvedTheme: "light", setPreference: () => undefined }),
}));

beforeEach(() => window.localStorage.clear());
afterEach(cleanup);

it("collapses the sidebar in the workflow editor without changing the saved choice", () => {
  const i18n = createI18n("en");
  const shell = () => (
    <I18nextProvider i18n={i18n}>
      <ConsoleShell>page</ConsoleShell>
    </I18nextProvider>
  );
  const isExpanded = () => screen.queryByRole("button", { name: /collapse/i }) !== null;
  route.path = "/agents";
  const view = render(shell());
  expect(isExpanded()).toBe(true);

  route.path = "/workflows/wf";
  view.rerender(shell());
  expect(isExpanded()).toBe(false);
  fireEvent.keyDown(document.body, { key: "[" });
  expect(isExpanded()).toBe(true);
  expect(window.localStorage.getItem(SIDEBAR_STORAGE_KEY)).toBeNull();

  route.path = "/agents";
  view.rerender(shell());
  expect(isExpanded()).toBe(true);
  route.path = "/workflows/wf";
  view.rerender(shell());
  expect(isExpanded()).toBe(false);
});
