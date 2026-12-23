// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { client as api, type DeploymentResponse, listAppDeploymentsQueryKey } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { DeploymentManagePage } from "./deployment-manage-page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: vi.fn<() => void>() }) }));

afterEach(cleanup);

function show(change: Partial<DeploymentResponse>) {
  // Only the deployment matters here: every other request stays unanswered.
  api.setConfig({
    baseUrl: "http://test.local",
    fetch: (() => new Promise(() => {})) as typeof fetch,
  });
  const deployment: DeploymentResponse = {
    id: "d1",
    app_id: "a1",
    kind: "widget",
    name: "Shop",
    code: "shop",
    enabled: false,
    allowed_origins: [],
    anonymous_enabled: true,
    appearance: {},
    history_enabled: true,
    jwks_url: null,
    jwt_audience: null,
    jwt_issuer: null,
    signing_keys: [],
    site_key: "site",
    created_at: "2026-12-23T00:00:00Z",
    ...change,
  };
  const queries = new QueryClient({
    defaultOptions: { queries: { staleTime: Infinity, retry: false } },
  });
  queries.setQueryData(listAppDeploymentsQueryKey({ path: { app_id: "a1" } }), [deployment]);
  render(
    <QueryClientProvider client={queries}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToastProvider>
          <DeploymentManagePage appId="a1" deploymentId="d1" />
        </ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

it("offers to delete an agent's only widget without opening the advanced settings", () => {
  show({});
  const advanced = screen.getByRole("button", { name: /Advanced settings/ });
  expect(advanced.getAttribute("aria-expanded")).toBe("false");
  expect(screen.getByRole("button", { name: "Delete" })).toBeTruthy();
});

it("leaves deleting a channel to removing its bot", () => {
  show({
    kind: "channel",
    channel: "telegram",
    connection_id: "c1",
    channel_settings: {
      access_mode: "anyone",
      allowed_users: [],
      connection_error: null,
      connection_state: "connected",
      discord_scope: "dm_only",
      mention_everyone: false,
      receive_mode: "webhook",
      show_sources: true,
      welcome_message: null,
    },
  });
  expect(screen.getByRole("button", { name: "Remove bot" })).toBeTruthy();
  expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
});
