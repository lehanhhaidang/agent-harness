// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it } from "vitest";

import { client as api } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { CallableWorkflows } from "./callable-workflows";
import { mcpConfig, workflowCurl } from "./snippets";

afterEach(cleanup);

const tool = (id: string, name: string, ready = true) => ({
  id: `00000000-0000-4000-8000-00000000000${id}`,
  tool_name: `workflow__${name.toLowerCase()}`,
  name,
  description: `Does ${name}.`,
  workflow_id: `00000000-0000-4000-9000-00000000000${id}`,
  workflow_name: name,
  ready,
});

function show(tools: ReturnType<typeof tool>[], listed: string[]) {
  const sent: string[][] = [];
  let now = listed;
  const answer = async (input: RequestInfo | URL) => {
    const request = input as Request;
    if (request.method === "PUT") {
      now = ((await request.json()) as { workflow_tool_ids: string[] }).workflow_tool_ids;
      sent.push(now);
    }
    const body = request.url.endsWith("/workflow-tools") ? tools : { workflow_tool_ids: now };
    return new Response(JSON.stringify(body), { headers: { "Content-Type": "application/json" } });
  };
  api.setConfig({ baseUrl: "http://test.local", fetch: answer as typeof fetch });
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <I18nextProvider i18n={createI18n("en")}>
        <CallableWorkflows deploymentId="00000000-0000-4000-a000-000000000001" />
      </I18nextProvider>
    </QueryClientProvider>,
  );
  return sent;
}

it("lists nothing at first and saves each choice at once", async () => {
  const [refund, report] = [tool("1", "Refund"), tool("2", "Report", false)];
  const sent = show([refund, report], []);

  const box = await screen.findByRole("checkbox", { name: /Refund/ });
  expect(box.getAttribute("aria-checked")).toBe("false");
  expect(screen.getByText(/off or not published/)).toBeTruthy();
  fireEvent.click(box);
  await waitFor(() => expect(sent).toEqual([[refund.id]]));
  await waitFor(() => expect(box.getAttribute("aria-checked")).toBe("true"));

  fireEvent.click(screen.getByRole("checkbox", { name: /Report/ }));
  await waitFor(() => expect(sent.at(-1)).toEqual([refund.id, report.id]));
});

it("says where to offer a workflow when there is none", async () => {
  show([], []);
  expect((await screen.findByRole("link")).getAttribute("href")).toBe("/tools/workflows");
});

it("gives examples that hold no key", () => {
  expect(workflowCurl("https://chat.example", "workflow__refund")).toContain(
    "https://chat.example/v1/workflows/workflow__refund/runs",
  );
  const config = JSON.parse(mcpConfig("https://chat.example"));
  expect(config.mcpServers.workflows.url).toBe("https://chat.example/v1/mcp");
  expect(mcpConfig("https://chat.example")).toContain("HARNESS_API_KEY");
});
