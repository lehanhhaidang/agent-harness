// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it } from "vitest";

import { client as api, type WorkflowToolResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { WorkflowsAsToolsPage } from "./workflows-as-tools";

const tool: WorkflowToolResponse = {
  id: "01a2a110-daf8-72d8-a60c-925fe2a76861",
  tool_name: "workflow__refund",
  name: "Refund",
  description: "Refund an order.",
  workflow_id: "01a2a110-daf8-72d8-a60c-925fe2a76862",
  workflow_name: "Orders",
  ready: false,
};

afterEach(cleanup);

it("shows what each tool starts and that a workflow that is off cannot be started", async () => {
  api.setConfig({
    baseUrl: "http://test.local",
    fetch: (async (request: Request) =>
      Response.json(request.url.endsWith("/workflow-tools") ? [tool] : [])) as typeof fetch,
  });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <I18nextProvider i18n={createI18n("en")}>
        <WorkflowsAsToolsPage workflows={[]} />
      </I18nextProvider>
    </QueryClientProvider>,
  );

  const link = await screen.findByRole("link", { name: "Starts Orders" });
  expect(link.getAttribute("href")).toBe(`/workflows/${tool.workflow_id}`);
  expect(screen.getByText("workflow__refund")).toBeTruthy();
  expect(screen.getByText("Workflow is off")).toBeTruthy();
});
