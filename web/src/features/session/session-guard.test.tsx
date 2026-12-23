// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { I18nProvider } from "@/shared/i18n";

import { SessionGuard, useCurrentAdmin } from "./session-guard";

const navigation = vi.hoisted(() => ({
  redirect: vi.fn<(path: string) => never>((path) => {
    throw new Error(`redirect:${path}`);
  }),
}));
vi.mock("next/navigation", () => navigation);

type QueryState = { data?: unknown; isError?: boolean; error?: unknown };
const queries = vi.hoisted(() => ({
  setup: {} as QueryState,
  me: {} as QueryState,
}));
vi.mock("./session-queries", () => ({
  useSetupStatus: () => queries.setup,
  useMe: () => ({ ...queries.me, refetch: vi.fn<() => void>() }),
}));

function Admin() {
  return <p>{useCurrentAdmin().role}</p>;
}

function renderGuard() {
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={new QueryClient()}>
      <I18nProvider language="en">{children}</I18nProvider>
    </QueryClientProvider>
  );
  return render(
    <SessionGuard>
      <Admin />
    </SessionGuard>,
    { wrapper },
  );
}

describe("SessionGuard", () => {
  beforeEach(() => {
    queries.setup = { data: { done: true, init_password_required: false, sign_up_allowed: false } };
    queries.me = {};
  });
  afterEach(cleanup);

  it("renders the page for a signed-in admin", () => {
    queries.me = { data: { account_id: "a", role: "owner", workspace_id: "w" } };

    renderGuard();

    expect(screen.getByText("owner")).toBeTruthy();
  });

  it("sends the browser to setup while the instance has no owner", () => {
    queries.setup = {
      data: { done: false, init_password_required: false, sign_up_allowed: false },
    };

    expect(renderGuard).toThrow("redirect:/setup");
  });

  it("sends the browser to sign-in without a valid session", () => {
    queries.me = { isError: true, error: { code: "invalid_session", message: "" } };

    expect(renderGuard).toThrow("redirect:/sign-in");
  });

  it("offers a retry when the session check fails for another reason", () => {
    queries.me = { isError: true, error: new TypeError("Failed to fetch") };

    renderGuard();

    expect(screen.getByRole("alert").textContent).toContain("Something went wrong");
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
  });
});
