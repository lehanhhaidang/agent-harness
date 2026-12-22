// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { listWorkflowsOptions, type WorkflowSummaryResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { WorkflowsPage } from "./workflows-page";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn<() => void>() }) }));
afterEach(cleanup);

const workflow: WorkflowSummaryResponse = {
  id: "wf",
  name: "Orders",
  description: "",
  enabled: true,
  next_run_at: null,
  triggers: ["schedule", "webhook"],
  last_run: { id: "r1", status: "failed", created_at: "2026-12-02T08:00:00Z" },
  published_version: 3,
  updated_at: "2026-12-01T00:00:00Z",
};

it("lists each workflow on one row with its own switch and opens templates on demand", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(listWorkflowsOptions().queryKey, [workflow]);
  render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToastProvider>
          <WorkflowsPage />
        </ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  expect(screen.getByRole("link", { name: "Orders" }).getAttribute("href")).toBe("/workflows/wf");
  expect(screen.getByRole("switch", { name: /Orders/ }).getAttribute("aria-checked")).toBe("true");
  expect(screen.getByRole("img", { name: "Schedule" })).toBeTruthy();
  expect(screen.getByRole("link", { name: /Last run .*Failed/ }).getAttribute("href")).toBe(
    "/workflows/wf/runs?run=r1",
  );
  expect(screen.queryByText("Preview")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Start from a template" }));
  expect((await screen.findAllByText("Preview")).length).toBeGreaterThan(0);
});
